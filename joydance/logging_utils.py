"""Shareable diagnostics for the optional safe debug mode."""

from copy import copy
import logging
from pathlib import PureWindowsPath
import re
import traceback

from .constants import PairingMethod


_URL = re.compile(r"\b(?:https?|wss?)://[^\s\"'<>]+", re.IGNORECASE)
_ADDRESS = re.compile(
    r"(?<![\w.])(?:(?:[\da-f]*:){2,}[\da-f:.]*(?:%[\w.-]+)?|(?:\d{1,3}\.){3}\d{1,3})(?![\w.])",
    re.IGNORECASE,
)
_IDENTIFIER = re.compile(
    r"(?<!\w)(?:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
    r"|(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}|[0-9a-f]{12})(?!\w)",
    re.IGNORECASE,
)
_CREDENTIAL = re.compile(r"\b(?:Bearer|(?:Ubi(?:Mobile)?|Efds)_v\d+)\s+(?:t=)?[\w.+~/=-]+", re.IGNORECASE)
_PRIVATE_FIELD = re.compile(
    r"(\b(?:pairing[_ -]?code|room[_ -]?(?:code|number)|(?:public|user|account|profile|player|guest|phone)[_ -]?id"
    r"|(?:player|profile)[_ -]?name|serial(?:[_ -]?number)?|(?:proxy-)?authorization|x-auth-token|(?:access[_ -]?)?token|password)"
    r"\b[\"']?\s*[:=]\s*)(?:Basic\s+)?(?:\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*'|\[[^\]\n]*\]|[^\s,;\]}]+)",
    re.IGNORECASE,
)
_DEVICE_FIELDS = ("vendor_id", "product_id", "usage_page", "usage", "bus_type", "interface_number")
_safe_formatter = None


def private_log_value(value, replacement="[redacted]"):
    return value if _safe_formatter is None else replacement


def register_controller_serial(serial):
    if _safe_formatter is not None and isinstance(serial, str) and serial:
        _safe_formatter.register_serial(serial)


def configure_logging(*, debug, safe_debug, log_path):
    global _safe_formatter
    handlers = [logging.StreamHandler()]
    if log_path:
        try:
            handlers.append(logging.FileHandler(log_path, mode="x" if safe_debug else "a", encoding="utf-8"))
        except FileExistsError:
            if safe_debug:
                raise SystemExit("Choose a new filename for the safe debug log.") from None
            raise
        except OSError:
            if safe_debug:
                raise SystemExit("Could not create the safe debug log.") from None
            raise

    _safe_formatter = SafeDebugFormatter(logging.BASIC_FORMAT) if safe_debug else None
    if _safe_formatter is not None:
        # Handler errors otherwise dump the original record to stderr.
        logging.raiseExceptions = False
        for handler in handlers:
            handler.setFormatter(_safe_formatter)
            handler.addFilter(
                lambda record: record.name in {"dance", "joydance"} or record.name.startswith("joydance.")
            )
    logging.basicConfig(
        handlers=handlers, level=logging.DEBUG if debug or safe_debug else logging.INFO, force=safe_debug
    )


class SafeDebugFormatter(logging.Formatter):
    def __init__(self, fmt):
        super().__init__(fmt)
        self._controllers = {}
        self._controller_pattern = None

    def register_serial(self, serial):
        key = serial.casefold()
        if key not in self._controllers:
            self._controllers[key] = f"[controller-{len(self._controllers) + 1}]"
            alternatives = "|".join(re.escape(item) for item in sorted(self._controllers, key=len, reverse=True))
            self._controller_pattern = re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)

    def format(self, record):
        try:
            return self._format_redacted(record)
        except Exception:
            return f"{record.levelname}:{record.name}:[log record omitted]"

    def _format_redacted(self, record):
        record = copy(record)
        record.exc_text = None
        record.stack_info = None
        if isinstance(record.args, dict):
            if "%(" in record.msg:
                record.args = {key: self._safe_argument(value) for key, value in record.args.items()}
            else:
                record.args = (self._safe_argument(record.args),)
        elif record.args:
            record.args = tuple(self._safe_argument(value) for value in record.args)
        message = super().format(record)
        # URLs can embed private addresses, query tokens, or a pairing code in their path.
        message = _URL.sub("[url]", message)
        message = _CREDENTIAL.sub("[credential]", message)
        if self._controller_pattern is not None:
            message = self._controller_pattern.sub(
                lambda match: self._controllers.get(match[0].casefold(), "[controller]"),
                message,
            )
        message = _PRIVATE_FIELD.sub(r"\1[redacted]", message)
        return _ADDRESS.sub("[ip]", _IDENTIFIER.sub("[id]", message))

    def _safe_argument(self, value):
        if isinstance(value, BaseException):
            return type(value).__name__
        if isinstance(value, dict):
            # Raw messages and controller enumeration can contain private values under unknown keys.
            summary = {key: value[key] for key in _DEVICE_FIELDS if type(value.get(key)) is int}
            method = value.get("pairing_method")
            if isinstance(method, str) and method in PairingMethod:
                summary["pairing_method"] = method
            return summary or "[payload redacted]"
        if isinstance(value, list):
            return ["[redacted]" if isinstance(item, str) else self._safe_argument(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self._safe_argument(item) for item in value)
        if isinstance(value, (bytes, bytearray)):
            return "[bytes redacted]"
        return value

    def formatException(self, exc_info):
        exception_type, _, frames = exc_info
        return "\n".join(
            [
                f"{PureWindowsPath(frame.filename).name}:{frame.lineno} in {frame.name}"
                for frame in traceback.extract_tb(frames)
            ]
            + [exception_type.__name__]
        )
