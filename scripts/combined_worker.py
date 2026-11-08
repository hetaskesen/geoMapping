"""Run Telegram retrieval and location extraction in one supervised service."""
import asyncio
import os
import signal
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


async def wait_or_stop(stop, seconds):
    try:
        await asyncio.wait_for(stop.wait(), timeout=seconds)
        return True
    except asyncio.TimeoutError:
        return False


async def stop_child(child):
    if child.returncode is not None:
        return
    try:
        child.terminate()
    except ProcessLookupError:
        return
    try:
        await asyncio.wait_for(child.wait(), timeout=30)
    except asyncio.TimeoutError:
        try:
            child.kill()
        except ProcessLookupError:
            pass
        await child.wait()


async def run_service(name, command, stop):
    failures = 0
    while not stop.is_set():
        child = None
        stopped = None
        exited = None
        started = asyncio.get_running_loop().time()
        try:
            child = await asyncio.create_subprocess_exec(*command, cwd=ROOT)
            print(f'{name} process started.', flush=True)
            exited = asyncio.create_task(child.wait())
            stopped = asyncio.create_task(stop.wait())
            await asyncio.wait((exited, stopped), return_when=asyncio.FIRST_COMPLETED)
            if stop.is_set():
                return
            print(f'{name} process exited ({child.returncode}); restarting this process only.', flush=True)
        except OSError as error:
            print(f'{name} process could not start ({type(error).__name__}); retrying.', flush=True)
        finally:
            if child:
                await stop_child(child)
            for task in (stopped, exited):
                if task and not task.done():
                    task.cancel()
            await asyncio.gather(*(task for task in (stopped, exited) if task), return_exceptions=True)
        if asyncio.get_running_loop().time() - started >= 60:
            failures = 0
        delay = min(5 * 2 ** min(failures, 4), 60)
        failures += 1
        if await wait_or_stop(stop, delay):
            return


async def run_combined(args):
    imports = [sys.executable, str(ROOT / 'scripts/telegram_worker.py'), '--imports-only',
               '--refresh-interval', str(args.refresh_interval)]
    locations = [sys.executable, str(ROOT / 'scripts/location_worker.py'), '--bootstrap-gazetteer']
    government = [sys.executable, str(ROOT / 'scripts/government_worker.py')]
    services = [('Telegram imports', imports), ('Government imports', government)]
    if all(os.environ.get(key) for key in ('OPENAI_API_KEY', 'OPENAI_MODEL', 'GEONAMES_DATABASE')):
        services.append(('Location extraction', locations))
    if args.once:
        # A one-shot import commits messages before the one-shot location pass.
        for name, command in services:
            child = await asyncio.create_subprocess_exec(*command, '--once', cwd=ROOT)
            try:
                code = await child.wait()
            finally:
                await stop_child(child)
            if code:
                raise RuntimeError(f'{name} exited with status {code}.')
        return
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for signum in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(signum, stop.set)
    print('Combined worker ready: ' + ', '.join(name for name, _ in services) + '.', flush=True)
    tasks = [asyncio.create_task(run_service(name, command, stop)) for name, command in services]
    try:
        await asyncio.gather(*tasks)
    finally:
        stop.set()
        await asyncio.gather(*tasks, return_exceptions=True)
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.remove_signal_handler(signum)
