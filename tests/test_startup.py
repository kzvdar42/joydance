import asyncio
import io
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import AsyncMock, MagicMock, patch
import warnings

from aiohttp.web import NotAppKeyWarning

import dance
from joydance import app_keys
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
            warnings.simplefilter("error", NotAppKeyWarning)
            warnings.simplefilter("error", DeprecationWarning)
            runpy.run_path(dance.__file__, run_name="__main__")

        run_app.assert_called_once()
        loop = run_app.call_args.kwargs["loop"]
        self.addCleanup(loop.close)
        self.assertEqual(loop.get_exception_handler().__name__, "asyncio_exception_handler")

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
                with (patch.object(dance, "JOYDANCE_VERSION", local),
                      patch.object(dance.aiohttp, "ClientSession", return_value=session),
                      patch("builtins.print") as printed):
                    await dance.on_startup({app_keys.LOADED_CONFIG_PATH: None, app_keys.SAVED_CONFIG_PATH: None})
                notice = f"Version {remote.removeprefix('v')} is available"
                self.assertEqual(any(notice in str(call) for call in printed.call_args_list), expected)
                session.get.assert_called_once()

    async def test_update_failures_have_a_short_timeout_and_do_not_stop_startup(self):
        for error in (TimeoutError(), dance.aiohttp.ClientConnectionError("offline"), RuntimeError("response unavailable")):
            with self.subTest(error=type(error).__name__):
                request = MagicMock()
                request.__aenter__ = AsyncMock(side_effect=error)
                session = MagicMock()
                session.__aenter__.return_value = session
                session.get.return_value = request
                with patch.object(dance.aiohttp, "ClientSession", return_value=session) as factory, \
                        patch("builtins.print"):
                    await dance.on_startup({app_keys.LOADED_CONFIG_PATH: None, app_keys.SAVED_CONFIG_PATH: None})
                self.assertEqual(factory.call_args.kwargs["timeout"].total, 3)
                self.assertEqual(session.get.call_count, 2)
                for request_call in session.get.call_args_list:
                    self.assertNotIn("ssl", request_call.kwargs)

    async def test_cancelling_startup_does_not_retry_the_update_check(self):
        request = MagicMock()
        request.__aenter__ = AsyncMock(side_effect=asyncio.CancelledError)
        session = MagicMock()
        session.__aenter__.return_value = session
        session.get.return_value = request
        with patch.object(dance.aiohttp, "ClientSession", return_value=session), patch("builtins.print"):
            with self.assertRaises(asyncio.CancelledError):
                await dance.on_startup({app_keys.LOADED_CONFIG_PATH: None, app_keys.SAVED_CONFIG_PATH: None})
        session.get.assert_called_once()

    async def test_banner_works_with_redirected_windows_output(self):
        output = io.BytesIO()
        stream = io.TextIOWrapper(output, encoding="cp1251")
        self.addCleanup(stream.close)
        response = MagicMock(status=200)
        response.json = AsyncMock(return_value={"tag_name": "v" + JOYDANCE_VERSION})
        request = MagicMock()
        request.__aenter__.return_value = response
        session = MagicMock()
        session.__aenter__.return_value = session
        session.get.return_value = request
        with patch.object(dance.sys, "stdout", stream), patch.object(dance.aiohttp, "ClientSession", return_value=session):
            await dance.on_startup({app_keys.LOADED_CONFIG_PATH: None, app_keys.SAVED_CONFIG_PATH: None})
        stream.flush()
        text = output.getvalue().decode("utf-8")
        self.assertIn("░", text)
        self.assertIn("Running version " + JOYDANCE_VERSION, text)
