import io
import logging
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from joydance import logging_utils


class SafeDebugTests(unittest.TestCase):
    def test_console_and_file_keep_diagnostics_and_redact_private_values(self):
        serial = "custom-controller-serial"
        payload = {
            "pairing_method": "jd23",
            "pairing_code": "07414458",
            "playerName": "Private Dancer",
            "credentials": {"secret": "private-token"},
        }
        try:
            raise ValueError("private exception detail")
        except ValueError:
            error = sys.exc_info()

        records = [
            logging.LogRecord("dance", logging.DEBUG, __file__, 1, "Pairing request: %s", (payload,), None),
            logging.LogRecord(
                "joydance.controllers.base",
                logging.DEBUG,
                __file__,
                1,
                "Devices: %s",
                (
                    [
                        {
                            "path": b"private-hid-path",
                            "serial_number": serial,
                            "product_id": 8198,
                            "vendor_id": 1406,
                        }
                    ],
                ),
                None,
            ),
            logging.LogRecord(
                "joydance", logging.DEBUG, __file__, 1, "%s: score=12345 offset=12.5 ms", (serial,), None
            ),
            logging.LogRecord(
                "joydance", logging.ERROR, __file__, 1, "%s: pairing error %s", (serial, error[1]), error
            ),
            logging.LogRecord(
                "joydance",
                logging.DEBUG,
                __file__,
                1,
                "Peer %s, %s and %s; pairing_code=%s; %s",
                (
                    "192.168.14.2:8080",
                    "[fe80::1234%eth0]",
                    "wss://host.local/private-code?token=room-secret",
                    "RC221122",
                    "Authorization: Bearer bearer-secret",
                ),
                None,
            ),
            logging.LogRecord("joydance", logging.DEBUG, __file__, 1, "%s", ("10.10.44.55",), None),
            logging.LogRecord("joydance", logging.DEBUG, __file__, 1, "Authorization: Basic YTpi", (), None),
            logging.LogRecord(
                "joydance",
                logging.DEBUG,
                __file__,
                1,
                "Stack captured",
                (),
                None,
                sinfo='Stack (most recent call last):\n  File "C:\\Users\\Private User\\dance.py", line 1',
            ),
            logging.LogRecord("joydance", logging.WARNING, __file__, 1, "Basic input reports received", (), None),
            logging.LogRecord("websockets.client", logging.DEBUG, __file__, 1, "wire payload raw-secret", (), None),
        ]
        console = io.StringIO()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "share.log"
            with (
                patch.object(sys, "stderr", console),
                patch.object(logging_utils, "_safe_formatter"),
                patch.object(logging, "raiseExceptions"),
                patch.object(logging, "basicConfig") as config,
            ):
                logging_utils.configure_logging(debug=False, safe_debug=True, log_path=path)
                self.assertEqual(config.call_args.kwargs["level"], logging.DEBUG)
                logging_utils.register_controller_serial(serial)
                handlers = config.call_args.kwargs["handlers"]
                try:
                    for record in records:
                        for handler in handlers:
                            handler.handle(record)
                finally:
                    for handler in handlers:
                        handler.close()
            self.assertEqual(console.getvalue(), path.read_text(encoding="utf-8"))

        output = console.getvalue()
        self.assertEqual(output.count("[controller-1]"), 2)
        for detail in (
            "score=12345 offset=12.5 ms",
            "'pairing_method': 'jd23'",
            "'vendor_id': 1406",
            "'product_id': 8198",
            "ValueError",
            "test_safe_debug.py:",
            "[ip]:8080",
            "Stack captured",
            "Basic input reports received",
        ):
            self.assertIn(detail, output)
        for private in (
            serial,
            "07414458",
            "Private Dancer",
            "private-token",
            "private-hid-path",
            "private exception detail",
            str(Path(__file__).parent),
            "192.168.14.2",
            "fe80::1234",
            "host.local",
            "private-code",
            "room-secret",
            "RC221122",
            "bearer-secret",
            "10.10.44.55",
            "raw-secret",
            "YTpi",
            "Private User",
        ):
            self.assertNotIn(private, output)
        self.assertIn("07414458", records[0].getMessage())

    def test_malformed_record_is_omitted_without_printing_raw_data(self):
        formatter = logging_utils.SafeDebugFormatter(logging.BASIC_FORMAT)
        record = logging.LogRecord("dance", logging.ERROR, __file__, 1, "%d", ("secret",), None)
        self.assertEqual(formatter.format(record), "ERROR:dance:[log record omitted]")

    def test_existing_log_is_preserved(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "existing.log"
            path.write_text("previous contents", encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "Choose a new filename"):
                logging_utils.configure_logging(debug=False, safe_debug=True, log_path=path)
            self.assertEqual(path.read_text(encoding="utf-8"), "previous contents")
