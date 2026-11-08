import asyncio
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from scripts.combined_worker import run_combined, run_service
from scripts.telegram_worker import run_configured_worker


class Child:
    def __init__(self, code=None):
        self.returncode = code
        self.exited = asyncio.Event()
        self.terminated = False
        if code is not None:
            self.exited.set()

    async def wait(self):
        await self.exited.wait()
        return self.returncode

    def terminate(self):
        self.terminated = True
        self.returncode = -15
        self.exited.set()

    def kill(self):
        self.returncode = -9
        self.exited.set()


class CombinedWorkerTests(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_stops_a_real_child_process(self):
        stop = asyncio.Event()
        started = asyncio.Event()
        children = []
        real_spawn = asyncio.create_subprocess_exec
        async def spawn(*command, **kwargs):
            child = await real_spawn(*command, **kwargs)
            children.append(child)
            started.set()
            return child
        with patch('scripts.combined_worker.asyncio.create_subprocess_exec', side_effect=spawn), patch('builtins.print'):
            task = asyncio.create_task(run_service('test', [sys.executable, '-c', 'import time; time.sleep(60)'], stop))
            try:
                await asyncio.wait_for(started.wait(), timeout=5)
            finally:
                stop.set()
                await asyncio.wait_for(task, timeout=5)
        self.assertIsNotNone(children[0].returncode)

    async def test_existing_startup_automatically_enables_both_tasks_with_environment(self):
        args = SimpleNamespace(once=False, imports_only=False, refresh_interval=300)
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key', 'OPENAI_MODEL': 'test-model', 'GEONAMES_DATABASE': 'test.sqlite3'}), \
                patch('scripts.combined_worker.run_combined', new_callable=AsyncMock) as combined, \
                patch('scripts.telegram_worker.run', new_callable=AsyncMock) as imports:
            await run_configured_worker(args)
            combined.assert_awaited_once_with(args)
            imports.assert_not_awaited()
            args.imports_only = True
            await run_configured_worker(args)
            imports.assert_awaited_once_with(args)

    async def test_missing_location_settings_keep_imports_working(self):
        args = SimpleNamespace(once=False, imports_only=False, refresh_interval=300)
        with patch.dict('os.environ', {}, clear=True), \
                patch('scripts.combined_worker.run_combined', new_callable=AsyncMock) as combined, \
                patch('scripts.telegram_worker.run', new_callable=AsyncMock) as imports, patch('builtins.print'):
            await run_configured_worker(args)
        imports.assert_not_awaited()
        combined.assert_awaited_once_with(args)

    async def test_failed_extraction_restarts_without_stopping_imports(self):
        imports = Child()
        failed_location = Child(1)
        restarted_location = Child()
        restarted = asyncio.Event()
        stops = asyncio.Event()
        location_starts = 0

        async def spawn(*command, **kwargs):
            nonlocal location_starts
            if command[0] == 'imports':
                return imports
            location_starts += 1
            if location_starts == 1:
                return failed_location
            restarted.set()
            return restarted_location

        with patch('scripts.combined_worker.asyncio.create_subprocess_exec', side_effect=spawn), \
                patch('scripts.combined_worker.wait_or_stop', new_callable=AsyncMock, return_value=False), \
                patch('builtins.print'):
            tasks = [asyncio.create_task(run_service('imports', ['imports'], stops)),
                     asyncio.create_task(run_service('locations', ['locations'], stops))]
            try:
                await asyncio.wait_for(restarted.wait(), timeout=2)
                self.assertIsNone(imports.returncode)
                self.assertFalse(imports.terminated)
                self.assertIsNone(restarted_location.returncode)
            finally:
                stops.set()
                await asyncio.wait_for(asyncio.gather(*tasks), timeout=2)
        self.assertTrue(imports.terminated)
        self.assertTrue(restarted_location.terminated)

    async def test_one_shot_import_finishes_before_location_pass(self):
        commands = []
        async def spawn(*command, **kwargs):
            commands.append(command)
            if len(commands) == 2:
                self.assertEqual(commands[0][-1], '--once')
                self.assertIn('--imports-only', commands[0])
            return Child(0)
        with patch('scripts.combined_worker.asyncio.create_subprocess_exec', side_effect=spawn), \
                patch.dict('os.environ', {'OPENAI_API_KEY': 'test-key', 'OPENAI_MODEL': 'test-model', 'GEONAMES_DATABASE': 'test.sqlite3'}):
            await run_combined(SimpleNamespace(once=True, refresh_interval=300))
        self.assertEqual(len(commands), 3)
        self.assertTrue(commands[1][1].endswith('government_worker.py'))
        self.assertIn('--bootstrap-gazetteer', commands[2])
        self.assertTrue(commands[2][1].endswith('location_worker.py'))

    async def test_one_shot_import_failure_does_not_start_extraction(self):
        with patch('scripts.combined_worker.asyncio.create_subprocess_exec', new_callable=AsyncMock, return_value=Child(1)) as spawn:
            with self.assertRaises(RuntimeError):
                await run_combined(SimpleNamespace(once=True, refresh_interval=300))
        spawn.assert_awaited_once()

    async def test_stop_during_restart_backoff_exits_without_restarting(self):
        stop = asyncio.Event()
        async def backoff(event, delay):
            self.assertEqual(delay, 5)
            event.set()
            return True
        with patch('scripts.combined_worker.asyncio.create_subprocess_exec', new_callable=AsyncMock, return_value=Child(1)) as spawn, \
                patch('scripts.combined_worker.wait_or_stop', side_effect=backoff), patch('builtins.print'):
            await run_service('locations', ['locations'], stop)
        spawn.assert_awaited_once()
