"""Check quota SQL and concurrent inserts in a disposable PostgreSQL database.

Requires local PostgreSQL binaries and psql. The minimal auth schema emulates
Supabase's auth.uid() and roles; no hosted project or credentials are used.
Run: python3 supabase/tests/check_limits.py
"""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import json
from public_snapshot import seed_snapshot, verify_snapshot
import os
import sys
import subprocess
import tempfile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--telegram', action='store_true', help='Also run mocked Telegram API/worker integration tests (use the project venv)')
parser.add_argument('--government', action='store_true', help='Also run government import and location worker integration tests')
parser.add_argument('--public-snapshot', type=Path, help='Replay a read-only hosted public-notice JSON snapshot before the cache migration')
args = parser.parse_args()
snapshot = json.loads(args.public_snapshot.read_text()) if args.public_snapshot else None

ROOT = Path(__file__).resolve().parents[2]
BIN = Path(subprocess.check_output(['pg_config', '--bindir'], text=True).strip())

def run(args, **kwargs):
    result = subprocess.run(args, text=True, capture_output=True, **kwargs)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return result

with tempfile.TemporaryDirectory(prefix='geomapper-quota-') as directory:
    temp = Path(directory)
    data = temp / 'data'
    run([str(BIN / 'initdb'), '-D', str(data), '-A', 'trust', '--no-locale', '-E', 'UTF8'])
    run([str(BIN / 'pg_ctl'), '-D', str(data), '-l', str(temp / 'postgres.log'), '-o', f'-k {temp} -h "" -p 55439', '-w', 'start'])
    try:
        command = ['psql', '-X', '-h', str(temp), '-p', '55439', '-d', 'postgres', '-v', 'ON_ERROR_STOP=1', '-At']
        def sql(query, check=True):
            result = subprocess.run(command, input=query, text=True, capture_output=True)
            if check and result.returncode:
                raise RuntimeError(result.stderr)
            return result
        sql('''create role anon; create role authenticated; create role service_role bypassrls;
            create schema auth; create table auth.users (id uuid primary key);
            create function auth.uid() returns uuid language sql stable as $$
              select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid
            $$;
            grant usage on schema auth to authenticated;
        ''')
        for path in sorted((ROOT / 'supabase/migrations').glob('*.sql')):
            if path.name == '20261108000000_public_updates.sql':
                # Simulate an installation with an existing retired subscription.
                sql("""insert into auth.users(id) values('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa');
                    select set_config('request.jwt.claim.sub','aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',false);
                    insert into public.maps(owner_id,name) values('aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa','Upgrade fixture');
                    select public.add_ny_government_updates(id) from public.maps where name='Upgrade fixture';
                    insert into public.messages(source_id,channel_id,message_id,published_at,text,url)
                      select s.id,-1,1,now(),'Retired imported record',s.url from public.sources s
                      join public.maps m on m.id=s.map_id where m.name='Upgrade fixture';
                """)
            if path.name == '20261108030000_shared_public_notices.sql':
                if snapshot:
                    seed_snapshot(sql, snapshot)
                sql((ROOT / 'supabase/tests/shared_public_seed.sql').read_text())
            sql(path.read_text())
            if path.name == '20261108030000_shared_public_notices.sql':
                sql((ROOT / 'supabase/tests/shared_public_upgrade.sql').read_text())
                print('Shared public cache upgrade and completed-result reuse: passed')
                if snapshot:
                    verify_snapshot(sql, snapshot)
            if path.name == '20261108000000_public_updates.sql':
                sql("""do $$ begin
                    if not exists(select 1 from public.sources s join public.maps m on m.id=s.map_id
                      where m.name='Upgrade fixture' and s.kind='public_updates') then
                      raise exception 'Upgrade did not convert subscription'; end if;
                    if exists(select 1 from public.messages m join public.sources s on s.id=m.source_id
                      join public.maps p on p.id=s.map_id where p.name='Upgrade fixture') then
                      raise exception 'Upgrade left retired records'; end if;
                    if (select count(*) from public.government_imports)<>3 then
                      raise exception 'Upgrade did not replace provider jobs'; end if;
                    if to_regprocedure('public.add_ny_government_updates(uuid)') is not null then
                      raise exception 'Retired endpoint still exists'; end if;
                    end $$;
                    delete from auth.users where id='aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa';
                """)
                print('Public update upgrade cleanup: passed')
        for file in ['ownership.sql', 'limits.sql', 'telegram_imports.sql', 'government_imports.sql', 'public_location_retries.sql', 'history.sql', 'downgrade.sql', 'feedback_and_events.sql', 'testing_premium.sql', 'event_dates_and_regions.sql', 'location_corrections.sql', 'filtered_sharing.sql', 'sharing_performance.sql', 'share_activity.sql', 'automatic_testing.sql', 'tutorial.sql', 'feature_slideshow.sql']:
            sql((ROOT / 'supabase/tests' / file).read_text())
            print(f'{file}: passed')
        if args.telegram:
            environment = dict(os.environ, DATABASE_URL=f'host={temp} port=55439 dbname=postgres')
            result = run([sys.executable, '-m', 'unittest', 'backend.test_telegram', '-v'], cwd=ROOT, env=environment)
            print(result.stderr.strip())
        if args.government:
            environment = dict(os.environ, DATABASE_URL=f'host={temp} port=55439 dbname=postgres')
            result = run([sys.executable, '-m', 'unittest', 'government.test_worker', 'government.test_natural', 'location_poc.test_production', '-v'], cwd=ROOT, env=environment)
            print(result.stderr.strip())
        owner = '44444444-4444-4444-8444-444444444444'
        sql(f"insert into auth.users(id) values ('{owner}');")
        def concurrent_request(query):
            return sql(f"begin; set local role authenticated; select set_config('request.jwt.claim.sub', '{owner}', true); {query}; select pg_sleep(0.05); commit;", check=False)
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda n: concurrent_request(f"insert into public.maps(name) values ('Map {n}')"), range(6)))
        assert sum(result.returncode == 0 for result in results) == 1
        assert all('The Free plan allows one map.' in result.stderr for result in results if result.returncode)
        assert sql(f"select count(*) from public.maps where owner_id = '{owner}'").stdout.strip() == '1'
        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(lambda n: concurrent_request(f"insert into public.sources(map_id,title,url) select id,'News {n}','https://t.me/concurrent_news_{n}' from public.maps"), range(6)))
        assert sum(result.returncode == 0 for result in results) == 3
        assert all('The Free plan allows three sources per map.' in result.stderr for result in results if result.returncode)
        assert sql('select count(*) from public.sources').stdout.strip() == '3'
        print('Six concurrent database requests: one map and three sources accepted; excess requests rejected.')
    finally:
        run([str(BIN / 'pg_ctl'), '-D', str(data), '-m', 'immediate', '-w', 'stop'])
