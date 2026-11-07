"""Run with python -m location_poc; output is newline-delimited JSON."""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from .pipeline import CachedGeocoder, PostalParser, SpacyExtractor, process_message, telegram_messages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--text", help="Process one message instead of the Telegram database")
    source.add_argument("--database", default=".telegram-data/kurdish-front-news.sqlite3")
    parser.add_argument("--limit", type=int, default=10, help="Newest messages, default 10")
    parser.add_argument("--model", default="en_core_web_sm", help="Installed spaCy NER pipeline")
    parser.add_argument("--context", help="Explicit geographic context, e.g. Iraq")
    parser.add_argument("--country-codes", help="Restrict matches to ISO country codes, e.g. iq,sy,tr")
    parser.add_argument("--geocoder", choices=["nominatim", "photon", "geonames"], default="nominatim")
    parser.add_argument("--regional", action="store_true", help="Add sample-derived regional place vocabulary")
    parser.add_argument("--gazetteer", default=os.environ.get("GEONAMES_DATABASE", ".telegram-data/geonames.sqlite3"))
    parser.add_argument("--domain", help="Override the geocoding host")
    parser.add_argument("--skip-postal", action="store_true", help="Test NER/geocoding without native libpostal; address fields stay empty")
    parser.add_argument("--user-agent", help="Application identification with your contact email")
    parser.add_argument("--cache", default=".telegram-data/geocodes.sqlite3")
    parser.add_argument("--output", help="New JSONL file; default stdout (existing files are preserved)")
    args = parser.parse_args()
    args.domain = args.domain or ("photon.komoot.io" if args.geocoder == "photon" else "nominatim.openstreetmap.org")
    if args.geocoder == "photon" and args.country_codes:
        parser.error("Photon adapter does not support --country-codes; use --context instead")
    if args.limit < 1:
        parser.error("--limit must be positive")
    if not args.user_agent and args.geocoder != "geonames":
        parser.error("--user-agent is required; identify your application and contact email")
    if args.domain == "nominatim.openstreetmap.org" and args.limit > 50:
        parser.error("Public Nominatim POC runs are limited to 50 messages; use your own --domain for bulk work")
    if args.domain == "photon.komoot.io" and args.limit > 50:
        parser.error("Public Photon POC runs are limited to 50 messages; use your own --domain for bulk work")
    geocoder = None
    output = None
    try:
        if args.regional:
            from .regional import RegionalExtractor
            extractor = RegionalExtractor(args.model)
        else:
            extractor = SpacyExtractor(args.model)
        postal = (lambda _: {}) if args.skip_postal else PostalParser()
        if args.geocoder == "geonames":
            from .gazetteer import GeoNamesGeocoder
            geocoder = GeoNamesGeocoder(args.gazetteer, args.country_codes)
        else:
            geocoder = CachedGeocoder(args.cache, args.user_agent, args.domain, args.country_codes, args.geocoder)
        if args.output:
            Path(args.output).parent.mkdir(parents=True, exist_ok=True)
            output = open(args.output, "x", encoding="utf-8")
        else:
            output = sys.stdout
        messages = ([{"text": args.text}] if args.text is not None
                    else telegram_messages(args.database, args.limit))
        for message in messages:
            result = process_message(message, extractor, postal, geocoder, args.context)
            if args.geocoder == "geonames":
                if args.regional:
                    from .context import check_parent_context
                    result = check_parent_context(result)
                result["attribution"] = "GeoNames (CC BY 4.0): https://www.geonames.org/"
            result["review_required"] = True
            result["historical_marker"] = (message.get("text") or "").lstrip().casefold().startswith("archives:")
            from .confidence import score_result
            result = score_result(result)
            result["models"] = {"extractor": args.model, "parser": "skipped" if args.skip_postal else "libpostal",
                                "geocoder": args.geocoder,
                                "regional_dictionary": args.regional,
                                "domain": None if args.geocoder == "geonames" else args.domain}
            print(json.dumps(result, ensure_ascii=False), file=output, flush=True)
    except (ImportError, OSError, ValueError, sqlite3.Error) as error:
        parser.exit(1, f"Setup/input error: {error}\nSee location_poc/README.md for installation.\n")
    finally:
        if geocoder:
            geocoder.close()
        if output is not None and output is not sys.stdout:
            output.close()


if __name__ == "__main__":
    main()
