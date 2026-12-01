import asyncio
import io
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import warnings

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import dance
from joydance import app_keys
from joydance import logging_utils
from joydance.constants import JOYDANCE_VERSION


class StartupTests(unittest.IsolatedAsyncioTestCase):
    def test_main_configures_web_server_without_startup_warnings(self):
        with (
            TemporaryDirectory() as directory,
            patch.object(sys, "argv", [dance.__file__]),
            patch("joydance.config_handler.get_config_paths", return_value=[str(Path(directory) / "config.cfg")]),
            patch("aiohttp.web.run_app") as run_app,
            warnings.catch_warnings(),
        ):
            warnings.simplefilter("error", web.NotAppKeyWarning)
            warnings.simplefilter("error", DeprecationWarning)
            runpy.run_path(dance.__file__, run_name="__main__")

        run_app.assert_called_once()
        loop = run_app.call_args.kwargs["loop"]
        self.addCleanup(loop.close)
        self.assertEqual(loop.get_exception_handler().__name__, "asyncio_exception_handler")
        app = run_app.call_args.args[0]
        self.assertIn("update_check_context", [context.__name__ for context in app.cleanup_ctx])

    async def test_update_notice_only_reports_newer_versions(self):
        for local, remote, expected in (
            ("1.0.0", "v0.6.0-beta3", False),
            ("1.0.0", "v0.5", False),
            ("1.0.0", "v1.0.0", False),
            ("1.0.0", "v1.0.0-rc.1", False),
            ("1.0.0", "v1.0.1", True),
            ("1.9.0", "v1.10.0", True),
            ("1.0.0-beta2", "v1.0.0-beta10", True),
            ("1.0.0-beta3", "v1.0.0", True),
        ):
            with self.subTest(local=local, remote=remote):
                response = MagicMock(status=200)
                response.json = AsyncMock(return_value={"tag_name": remote})
                request = MagicMock()
                request.__aenter__.return_value = response
                session = MagicMock()
                session.__aenter__.return_value = session
                session.get.return_value = request
                with (
                    patch.object(dance, "JOYDANCE_VERSION", local),
                    patch.object(dance.aiohttp, "ClientSession", return_value=session),
                    patch("builtins.print") as printed,
                ):
                    await dance.check_for_updates()
                notice = f"Version {remote.removeprefix('v')} is available"
                self.assertEqual(any(notice in str(call) for call in printed.call_args_list), expected)
                session.get.assert_called_once()

    async def test_update_requests_use_a_short_timeout_and_fall_back_to_tags(self):
        for error in (
            TimeoutError(),
            dance.aiohttp.ClientConnectionError("offline"),
            RuntimeError("response unavailable"),
        ):
            with self.subTest(error=type(error).__name__):
                request = MagicMock()
                request.__aenter__ = AsyncMock(side_effect=error)
                session = MagicMock()
                session.__aenter__.return_value = session
                session.get.return_value = request
                with (
                    patch.object(dance.aiohttp, "ClientSession", return_value=session) as factory,
                    patch("builtins.print"),
                ):
                    await dance.check_for_updates()
                self.assertEqual(factory.call_args.kwargs["timeout"].total, 3)
                self.assertEqual(session.get.call_count, 2)
                for request_call in session.get.call_args_list:
                    self.assertNotIn("ssl", request_call.kwargs)

    async def test_web_server_starts_while_update_check_waits_and_cancels_it_on_shutdown(self):
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def wait_for_release():
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                cancelled.set()
                raise

        async def ready(_request):
            return web.Response(text="ready")

        request = MagicMock()
        request.__aenter__ = AsyncMock(side_effect=wait_for_release)
        session = MagicMock()
        session.__aenter__.return_value = session
        session.get.return_value = request
        app = web.Application()
        app[app_keys.LOADED_CONFIG_PATH] = app[app_keys.SAVED_CONFIG_PATH] = None
        app.on_startup.append(dance.on_startup)
        app.cleanup_ctx.append(dance.update_check_context)
        app.router.add_get("/", ready)
        client = TestClient(TestServer(app))
        with patch.object(dance.aiohttp, "ClientSession", return_value=session), patch("builtins.print"):
            try:
                async with asyncio.timeout(2):
                    await client.start_server()
                    await started.wait()
                    async with client.get("/") as response:
                        self.assertEqual(await response.text(), "ready")
                self.assertFalse(cancelled.is_set())
            finally:
                await asyncio.wait_for(client.close(), 2)
        self.assertTrue(cancelled.is_set())
        session.get.assert_called_once()
        session.__aexit__.assert_awaited_once()

    async def test_banner_works_with_redirected_windows_output(self):
        output = io.BytesIO()
        stream = io.TextIOWrapper(output, encoding="cp1251")
        self.addCleanup(stream.close)
        with patch.object(dance.sys, "stdout", stream):
            await dance.on_startup({app_keys.LOADED_CONFIG_PATH: None, app_keys.SAVED_CONFIG_PATH: None})
        stream.flush()
        text = output.getvalue().decode("utf-8")
        self.assertIn("░", text)
        self.assertIn("Running version " + JOYDANCE_VERSION, text)

    async def test_safe_debug_hides_config_path_on_startup(self):
        app = web.Application()
        app[app_keys.LOADED_CONFIG_PATH] = app[app_keys.SAVED_CONFIG_PATH] = r"C:\Users\Private User\config.cfg"
        with patch.object(logging_utils, "_safe_formatter", object()), patch("builtins.print") as printed:
            await dance.on_startup(app)
        printed.assert_any_call("Loading & saving config to:", "[path]")
        self.assertNotIn("Private User", str(printed.call_args_list))
