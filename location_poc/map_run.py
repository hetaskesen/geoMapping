"""Resolve a saved semantic evaluation, then optionally publish it to one source.

resolve makes candidate-selection API requests but never repeats event extraction.
publish uses a saved preview and makes no API requests. No worker stop is needed.
"""
import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
from uuid import UUID

from .evaluate import (DEFAULT_LABELS, load_labels, read_json, require, save_progress,
                       validate_result, write_new)
from .gazetteer import GeoNamesGeocoder
from .llm import ExtractionAPIError, OpenAIExtractor
from .production import prepare_events

VERSION = 'saved-semantic-map-v1'
MAP_ROLES = {'event_site', 'affected_area', 'destination'}


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def eligible(event, include_planned):
    return (event['kind'] in ('incident', 'development') and event['assertion'] != 'denied'
            and event['time_status'] in (('current', 'unknown', 'planned') if include_planned
                                         else ('current', 'unknown')))


def prepare_semantic_rows(record, prediction, geocode, model, include_planned=False):
    validate_result(prediction, record['text'])
    adapted, metadata, unmapped = [], [], []
    for index, event in enumerate(prediction['events']):
        if not eligible(event, include_planned):
            continue
        assessment = {'percent': None, 'calibrated': False, 'version': VERSION,
                      'event_type': event['event_type'], 'topic': event['topic'],
                      'kind': event['kind'], 'assertion': event['assertion'],
                      'time_status': event['time_status'], 'event_evidence': event['evidence'],
                      'source_event_index': index, 'geographic_context': event['places']}
        title = event['evidence'].strip()[:200]
        sites = []
        for place in event['places']:
            if place['role'] in MAP_ROLES:
                sites.append({**place, 'evidence': place['mention'], 'role': 'event_site'})
                metadata.append({**assessment, 'geographic_role': place['role'],
                                 'lookup_name': place['lookup_name']})
        if sites:
            # Semantic place evidence may be elsewhere in the current post.
            # Give the resolver the full source while preserving the original
            # event quote separately in the stored assessment.
            adapted.append({'summary': title, 'evidence': record['text'],
                            'assertion': event['assertion'], 'time_status': event['time_status'],
                            'places': sites})
        else:
            unmapped.append({'title': title, 'latitude': None, 'longitude': None,
                             'location_assessment': {**assessment, 'precision': 'unknown',
                                 'evidence': event['evidence'], 'resolution_status': 'no_geography',
                                 'note': 'Reported development has no identified event site or affected area.'}})
    rows = prepare_events({'text': record['text']}, {'events': adapted}, geocode, model,
                          include_planned=include_planned)
    require(len(rows) == len(metadata), 'Resolved row/semantic metadata mismatch')
    for row, meta in zip(rows, metadata):
        row['location_assessment'].update(meta)
    return rows + unmapped


def preview_summary(preview):
    rows = [row for result in preview['results'] for row in result.get('rows', [])]
    mapped = [row for row in rows if row['latitude'] is not None and row['longitude'] is not None]
    return {'messages_resolved': sum(r['status'] == 'ok' for r in preview['results']),
            'messages_failed': sum(r['status'] != 'ok' for r in preview['results']),
            'mapped_reports': len(mapped), 'distinct_positions': len({(r['latitude'], r['longitude']) for r in mapped}),
            'unmapped_reports': len(rows) - len(mapped),
            'resolution_statuses': dict(Counter(r['location_assessment']['resolution_status'] for r in rows))}


def validate_preview_result(result):
    require(result['status'] == 'ok', 'Cannot publish a failed resolution')
    require(result['text_sha256'] == fingerprint(result['text']), 'Preview text fingerprint mismatch')
    require(isinstance(result.get('rows'), list), 'Preview rows missing')
    for row in result['rows']:
        lat, lon = row['latitude'], row['longitude']
        valid = (lat is None and lon is None) or (
            type(lat) in (int, float) and type(lon) in (int, float) and
            math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180)
        require(valid, 'Invalid preview coordinate pair')
        require(isinstance(row['title'], str) and bool(row['title'].strip()), 'Invalid preview title')
        assessment = row['location_assessment']
        require(assessment.get('version') == VERSION, 'Unknown preview assessment version')
        require(assessment.get('percent') is None and assessment.get('calibrated') is False,
                'Preview must not claim calibrated location confidence')


def publish_one(db, source_id, result):
    """Atomically replace rows only for unchanged messages in the selected source.

    Match the message->job lock order of the edit trigger/worker. Skip a running
    job, and complete queued jobs under lock so the worker does not overwrite
    this import. Edits after commit still invalidate these rows normally.
    """
    from psycopg.types.json import Jsonb
    validate_preview_result(result)
    with db.transaction():
        message = db.execute('''select id,text,published_at from public.messages
            where id=%s and source_id=%s for update''', (result['message_id'], source_id)).fetchone()
        if not message:
            return 'missing_or_other_source'
        if (fingerprint(message['text']) != result['text_sha256'] or
                message['published_at'] != datetime.fromisoformat(result['published_at'])):
            return 'source_changed'
        job = db.execute('''select status from public.location_jobs
            where message_id=%s for update''', (result['message_id'],)).fetchone()
        if not job:
            return 'missing_job'
        if job['status'] == 'running':
            return 'worker_busy'
        db.execute('delete from public.events where message_id=%s', (result['message_id'],))
        for row in result['rows']:
            db.execute('''insert into public.events(message_id,title,latitude,longitude,location_assessment)
                values (%s,%s,%s,%s,%s)''', (result['message_id'], row['title'],
                    row['latitude'], row['longitude'], Jsonb(row['location_assessment'])))
        db.execute('''update public.location_jobs set status='completed',revision=revision+1,
            error=null,updated_at=now() where message_id=%s''', (result['message_id'],))
    return 'published'


def validate_saved_run(labels, run):
    require(run.get('engine') == 'semantic', 'Input must be a saved semantic capture')
    require(run.get('benchmark_version') == labels['version'], 'Benchmark version mismatch')
    by_id = {r['message_id']: r for r in labels['records']}
    results = run['results']
    ids = [r['message_id'] for r in results]
    require(bool(ids) and len(ids) == len(set(ids)), 'Empty or duplicate capture IDs')
    require(set(ids) <= set(by_id), 'Capture contains unknown messages')
    for result in results:
        record = by_id[result['message_id']]
        require(result['status'] == 'ok', f"Message {result['message_id']} is not fully validated")
        require(result['text_sha256'] == record['text_sha256'], 'Capture source text mismatch')
        validate_result(result['prediction'], record['text'])
    return by_id


def reusable_results(preview, run, records, model, include_planned):
    require(preview.get('version') == VERSION, 'Unknown resume preview version')
    require(preview.get('extraction_model') == run.get('model') and
            preview.get('resolution_model') == model and
            preview.get('include_planned') == include_planned, 'Resume model or planned-event policy differs')
    allowed = {result['message_id'] for result in run['results']}
    results = {}
    for result in preview['results']:
        identifier = result['message_id']
        require(identifier in allowed and identifier not in results, 'Unknown or duplicate resume ID')
        record = records[identifier]
        require(result['text_sha256'] == record['text_sha256'] and
                result['text'] == record['text'] and result['published_at'] == record['published_at'],
                'Resume source text/publication differs')
        if result['status'] == 'ok':
            validate_preview_result(result)
        results[identifier] = result
    return {identifier: result for identifier, result in results.items() if result['status'] == 'ok'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    resolve = commands.add_parser('resolve', help='Resolve saved extractions; no Supabase writes')
    resolve.add_argument('--input', type=Path, required=True)
    resolve.add_argument('--output', type=Path, required=True)
    resolve.add_argument('--labels', type=Path, default=DEFAULT_LABELS)
    resolve.add_argument('--gazetteer', default=os.getenv('GEONAMES_DATABASE'))
    resolve.add_argument('--model', default=os.getenv('OPENAI_MODEL'))
    resolve.add_argument('--include-planned', action='store_true')
    resolve.add_argument('--resume', type=Path, help='Reuse successful rows from a saved preview; retry failures/missing messages')
    publish = commands.add_parser('publish', help='Write resolved rows to one Supabase source; no API requests')
    publish.add_argument('--input', type=Path, required=True)
    publish.add_argument('--source', type=UUID, required=True)
    args = parser.parse_args()
    try:
        if args.command == 'resolve':
            require(args.gazetteer and args.model, 'Set --gazetteer and --model or their environment variables')
            require(not args.output.exists() and args.output.parent.is_dir(), 'Output exists or parent is missing')
            labels, run = load_labels(args.labels), read_json(args.input)
            records = validate_saved_run(labels, run)
            reuse = reusable_results(read_json(args.resume), run, records, args.model,
                                     args.include_planned) if args.resume else {}
            preview = {'version': VERSION, 'extraction_model': run.get('model'), 'resolution_model': args.model,
                       'include_planned': args.include_planned, 'created_at': datetime.now(timezone.utc).isoformat(),
                       'results': []}
            with closing(GeoNamesGeocoder(args.gazetteer)) as geocode:
                model = OpenAIExtractor(args.model)
                write_new(args.output, preview)
                for captured in run['results']:
                    record = records[captured['message_id']]
                    if record['message_id'] in reuse:
                        result = reuse[record['message_id']]
                        preview['results'].append(result)
                        save_progress(args.output, preview)
                        print(f"{record['message_id']}: reused, {len(result['rows'])} rows", flush=True)
                        continue
                    result = {k: record[k] for k in ('message_id', 'text', 'text_sha256', 'published_at')}
                    result['status'] = 'ok'
                    try:
                        result['rows'] = prepare_semantic_rows(record, captured['prediction'], geocode, model,
                                                               args.include_planned)
                    except (ValueError, OSError) as error:
                        result.update(status='error', error=f'{type(error).__name__}: {error}')
                        if isinstance(error, ExtractionAPIError):
                            result['api_status'] = error.status
                    preview['results'].append(result)
                    save_progress(args.output, preview)
                    print(f"{record['message_id']}: {result['status']}, {len(result.get('rows', []))} rows", flush=True)
                    if result.get('api_status') in (400, 401, 403, 404, 429):
                        print('Stopping after API configuration/rate-limit error. Partial preview saved.', flush=True)
                        break
            print(json.dumps(preview_summary(preview), indent=2))
        else:
            import psycopg
            from psycopg.rows import dict_row
            preview = read_json(args.input)
            require(preview.get('version') == VERSION, 'Unknown preview version')
            ids = [r['message_id'] for r in preview['results']]
            require(bool(ids) and len(ids) == len(set(ids)), 'Empty or duplicate preview IDs')
            for result in preview['results']:
                if result['status'] == 'ok':
                    validate_preview_result(result)
            counts = Counter()
            with psycopg.connect(os.environ['DATABASE_URL'], autocommit=True, row_factory=dict_row) as db:
                for result in preview['results']:
                    status = publish_one(db, args.source, result) if result['status'] == 'ok' else 'resolution_failed'
                    counts[status] += 1
                    print(f"{result['message_id']}: {status}", flush=True)
            print(json.dumps(dict(counts), indent=2))
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f'Map run failed: {error}\n')


if __name__ == '__main__':
    main()
