import asyncio
import functools
from struct import Struct
import time
import threading
import math
import logging

import hid

from .constants import (JOYCON_L_PRODUCT_ID, JOYCON_PRODUCT_IDS,
                        JOYCON_R_PRODUCT_ID, JOYCON_PRO_PRODUCT_ID, JOYCON_VENDOR_ID)
from joydance.controllers.hid_executor import HID_EXECUTOR
from joydance.logging_utils import private_log_value, register_controller_serial
from joydance.utils.errors import ControllerConnectionError


logger = logging.getLogger(__name__)
_ACCEL_SAMPLE = Struct("<hhh")
_ACCEL_SAMPLE_OFFSETS = (13, 25, 37)


class JoyCon:
    _INPUT_REPORT_SIZE = 49
    _COMMAND_OUTPUT_REPORT_SIZE = 0x31
    _BASIC_OUTPUT_REPORT_SIZE = 0x0A
    _INPUT_REPORT_PERIOD = 0.015
    _INPUT_READ_TIMEOUT_MS = 100
    _RUMBLE_DATA = b'\x00\x01\x40\x40\x00\x01\x40\x40'

    vendor_id: int
    product_id: int
    serial: str | None
    simple_mode: bool
    color_body: tuple[int, int, int]
    color_btn: tuple[int, int, int]
    stick_cal: dict[str, list[int]]

    def __init__(
        self, vendor_id: int, product_id: int, serial: str | None = None, simple_mode=False,
        *, gyro_shutdown: bool = False,
    ):
        if vendor_id != JOYCON_VENDOR_ID:
            raise ValueError(f'vendor_id is invalid: {vendor_id!r}')

        if product_id not in JOYCON_PRODUCT_IDS:
            raise ValueError(f'product_id is invalid: {product_id!r}')

        self.vendor_id = vendor_id
        self.product_id = product_id
        self.serial = serial
        register_controller_serial(serial)
        # Keep the flag for caller compatibility. JoyDance always requests full 0x30 reports.
        self.simple_mode = simple_mode

        self._rumble_enabled = True
        self._first_connection_timeout = 1
        self.reconnect_timeout = 1
        # Max attempts for SPI read + sensor setup after HID open (each failure sleeps reconnect_timeout)
        self._max_setup_attempts = 10
        # Seconds to wait for a subcommand reply. A JoyCon emits 0x30 reports at
        # about 60Hz, so report-count based timeouts expire too quickly.
        self._subcommand_response_timeout = 5.0
        self._subcommand_resend_interval = 0.25
        self._first_report_attempts = 30
        # Seconds to wait for first 0x30 input report after setup (thread must publish is_connected)
        self._first_input_report_timeout = 5.0
        # Short Bluetooth gaps are tolerated; only full reports prove the stream is usable.
        self._input_report_timeout = 2.0

        # setup internal state
        self._rumble_data = self._RUMBLE_DATA
        self._player_lamp_pattern = 8  # Unassigned, matching JoyConWrapper's fallback pattern.
        self._input_hooks = []
        self._input_report = bytes(self._INPUT_REPORT_SIZE)
        self._input_report_deadline = None
        self._accel_reports = None
        self._imu_enabled = False
        self._imu_ready = False
        self._idle_imu_shutdown = True
        self._gyro_shutdown = gyro_shutdown
        self._gyro_shutdown_checked = False
        self._gyro_shutdown_supported = False
        self._packet_number = 0
        self.color_body = (128, 128, 128)
        self.color_btn = (255, 255, 255)
        self.color_grip_left = None
        self.color_grip_right = None
        self.deadzone = {"left": 0, "right": 0}
        self._set_default_stick_calibration()
        self._set_default_accel_calibration()

        # connection state
        self._joycon_device = None
        self._input_reader_thread = None
        self._input_reader_gate = threading.Event()
        self._input_reader_lock = threading.Lock()
        self.is_connected = threading.Event()
        self._should_run = threading.Event()
        self._connect_lock = asyncio.Lock()
        self._connection_lifecycle_lock = threading.Lock()
        self._connection_generation = 0
        self._active_connection_cancel = None
        self._closed = False
        self._loop = None
        self._reconnect_future = None
        self._was_state_initialized = False

    @property
    def was_state_initialized(self):
        """Returns true if internal state was read from hid and populated."""
        return self._was_state_initialized

    def _get_connection_generation(self):
        with self._connection_lifecycle_lock:
            return self._connection_generation

    def _ensure_connection_request_is_current(self, request_generation):
        with self._connection_lifecycle_lock:
            is_current = request_generation == self._connection_generation
        if not is_current:
            raise ControllerConnectionError(
                f"{id(self)} {self.serial}: connection request was stopped"
            )

    def _begin_connection_attempt(self, request_generation, allow_reopen):
        with self._connection_lifecycle_lock:
            if request_generation != self._connection_generation:
                raise ControllerConnectionError(
                    f"{id(self)} {self.serial}: connection request was stopped"
                )
            if self._closed:
                if not allow_reopen:
                    raise ControllerConnectionError(
                        f"{id(self)} {self.serial}: controller is closed"
                    )
                reopening_after_close = True
                self._closed = False
            else:
                reopening_after_close = False

            connection_cancel = threading.Event()
            self._active_connection_cancel = connection_cancel
            return (
                self._connection_generation,
                connection_cancel,
                reopening_after_close,
            )

    def _is_connection_attempt_current(self, connection_generation, connection_cancel):
        with self._connection_lifecycle_lock:
            return (
                not self._closed
                and connection_generation == self._connection_generation
                and self._active_connection_cancel is connection_cancel
                and not connection_cancel.is_set()
            )

    def _ensure_connection_attempt_is_current(
        self,
        connection_generation,
        connection_cancel,
    ):
        if not self._is_connection_attempt_current(
            connection_generation,
            connection_cancel,
        ):
            raise ControllerConnectionError(
                f"{id(self)} {self.serial}: connection attempt was stopped"
            )

    def _ensure_active_connection_is_not_stopped(self):
        with self._connection_lifecycle_lock:
            connection_cancel = self._active_connection_cancel
            is_stopped = self._closed or (
                connection_cancel is not None and connection_cancel.is_set()
            )
        if is_stopped:
            raise ControllerConnectionError(
                f"{id(self)} {self.serial}: connection attempt was stopped"
            )

    def _wait_for_connection(
        self,
        connection_generation,
        connection_cancel,
        timeout,
    ):
        deadline = time.monotonic() + timeout
        while not connection_cancel.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            if self.is_connected.wait(min(0.1, remaining)):
                return True
        self._ensure_connection_attempt_is_current(
            connection_generation,
            connection_cancel,
        )
        return False

    async def _run_in_thread(self, func, *args):
        """Run a blocking call in a thread and finish safely on cancellation."""
        loop = asyncio.get_running_loop()
        task = asyncio.ensure_future(
            loop.run_in_executor(HID_EXECUTOR, functools.partial(func, *args))
        )
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            with self._connection_lifecycle_lock:
                if self._active_connection_cancel is not None:
                    self._active_connection_cancel.set()
            try:
                await asyncio.shield(task)
            except Exception:
                logger.debug(
                    "%s: blocking reconnect step failed after cancellation",
                    self.serial,
                    exc_info=True,
                )
            raise

    async def connect(self):
        """Connect to the JoyCon."""
        request_generation = self._get_connection_generation()
        return await self._connect(request_generation, allow_reopen=True)

    async def _connect(self, request_generation, allow_reopen):
        self._loop = asyncio.get_running_loop()
        was_queued = self._connect_lock.locked()
        async with self._connect_lock:
            self._ensure_connection_request_is_current(request_generation)
            if was_queued and self.is_connected.is_set():
                return True
            connection_generation = None
            connection_cancel = None
            reopening_after_close = False
            is_connected = False
            connection_cancelled = False
            try:
                (
                    connection_generation,
                    connection_cancel,
                    reopening_after_close,
                ) = self._begin_connection_attempt(request_generation, allow_reopen)
                with self._connection_lifecycle_lock:
                    if (
                        self._closed
                        or connection_generation != self._connection_generation
                        or self._active_connection_cancel is not connection_cancel
                        or connection_cancel.is_set()
                    ):
                        raise ControllerConnectionError(
                            f"{id(self)} {self.serial}: connection attempt was stopped"
                        )
                    self._input_reader_gate.clear()
                    self.is_connected.clear()

                if reopening_after_close:
                    previous_reader = self._input_reader_thread
                    if previous_reader is not None and previous_reader.is_alive():
                        await self._run_in_thread(
                            previous_reader.join,
                            self._first_input_report_timeout,
                        )
                        self._ensure_connection_attempt_is_current(
                            connection_generation,
                            connection_cancel,
                        )
                        if previous_reader.is_alive():
                            raise ControllerConnectionError(
                                f"{id(self)} {self.serial}: previous input reader did not stop"
                            )

                await self._run_in_thread(self._wait_for_input_reader)
                self._ensure_connection_attempt_is_current(
                    connection_generation,
                    connection_cancel,
                )

                if self._joycon_device:
                    try:
                        await self._run_in_thread(self._close)
                    except Exception:
                        logger.debug("%s: error closing device before reconnect", self.serial, exc_info=True)
                    self._ensure_connection_attempt_is_current(
                        connection_generation,
                        connection_cancel,
                    )

                for attempt in range(self._max_setup_attempts):
                    self._ensure_connection_attempt_is_current(
                        connection_generation,
                        connection_cancel,
                    )
                    try:
                        await self._run_in_thread(
                            self._connect_hid,
                            connection_generation,
                            connection_cancel,
                        )
                        self._ensure_connection_attempt_is_current(
                            connection_generation,
                            connection_cancel,
                        )
                        break
                    except Exception as exc:
                        # A close while HID setup was running must not be treated as
                        # an ordinary setup failure followed by another open attempt.
                        self._ensure_connection_attempt_is_current(
                            connection_generation,
                            connection_cancel,
                        )
                        logger.debug("%s %s: error in _connect_hid", id(self), self.serial, exc_info=True)
                        if attempt >= self._max_setup_attempts - 1:
                            await self._run_in_thread(self._close)
                            self._ensure_connection_attempt_is_current(
                                connection_generation,
                                connection_cancel,
                            )
                            raise ControllerConnectionError(
                                f"{id(self)} {self.serial}: connect setup failed after "
                                f"{self._max_setup_attempts} attempts"
                            ) from exc
                        await asyncio.sleep(self.reconnect_timeout)
                        self._ensure_connection_attempt_is_current(
                            connection_generation,
                            connection_cancel,
                        )

                with self._connection_lifecycle_lock:
                    if (
                        self._closed
                        or connection_generation != self._connection_generation
                        or self._active_connection_cancel is not connection_cancel
                        or connection_cancel.is_set()
                    ):
                        raise ControllerConnectionError(
                            f"{id(self)} {self.serial}: connection attempt was stopped"
                        )
                    self._input_reader_gate.set()
                    self._should_run.set()

                started_new_input_thread = False
                if (
                    self._input_reader_thread is None
                    or not self._input_reader_thread.is_alive()
                ):
                    self._input_reader_thread = threading.Thread(
                        target=self._run_input_reader, daemon=True,
                    )
                    self._input_reader_thread.start()
                    started_new_input_thread = True
                self._ensure_connection_attempt_is_current(
                    connection_generation,
                    connection_cancel,
                )
                is_connected = await self._run_in_thread(
                    self._wait_for_connection,
                    connection_generation,
                    connection_cancel,
                    self._first_input_report_timeout,
                )
                self._ensure_connection_attempt_is_current(
                    connection_generation,
                    connection_cancel,
                )
                if not is_connected:
                    # Only tear down the reader thread if this connect attempt started it.
                    # On reconnect, keep _should_run so the existing thread can recover via OSError/reconnect.
                    if started_new_input_thread:
                        self._should_run.clear()
                    try:
                        await self._run_in_thread(self._close)
                    except Exception:
                        logger.debug("%s: error closing device after input report timeout", self.serial, exc_info=True)
                    raise ControllerConnectionError(
                        f"{id(self)} {self.serial}: timeout waiting for first input report (0x30)"
                    )
            except asyncio.CancelledError:
                connection_cancelled = True
                raise
            finally:
                connection_stopped = False
                if connection_cancel is not None:
                    with self._connection_lifecycle_lock:
                        connection_stopped = (
                            connection_cancelled
                            or connection_generation != self._connection_generation
                            or self._active_connection_cancel is not connection_cancel
                            or connection_cancel.is_set()
                            or self._closed
                        )
                        if connection_stopped:
                            self._should_run.clear()
                            self.is_connected.clear()
                        if not is_connected:
                            self._input_reader_gate.set()
                        if self._active_connection_cancel is connection_cancel:
                            self._active_connection_cancel = None

                if connection_stopped:
                    try:
                        self._close()
                    except Exception:
                        logger.debug(
                            "%s: error closing device after stopped connection attempt",
                            self.serial,
                            exc_info=True,
                        )
            return is_connected

    def _connect_hid(self, connection_generation, connection_cancel):
        self._ensure_connection_attempt_is_current(
            connection_generation,
            connection_cancel,
        )
        try:
            joycon_device = self._open(
                self.vendor_id,
                self.product_id,
                self.serial,
            )

            with self._connection_lifecycle_lock:
                if (
                    not self._closed
                    and connection_generation == self._connection_generation
                    and self._active_connection_cancel is connection_cancel
                    and not connection_cancel.is_set()
                ):
                    self._joycon_device = joycon_device
                    joycon_device = None

            if joycon_device is not None:
                try:
                    joycon_device.close()
                finally:
                    self._ensure_connection_attempt_is_current(
                        connection_generation,
                        connection_cancel,
                    )

            if connection_cancel.wait(self._first_connection_timeout):
                self._ensure_connection_attempt_is_current(
                    connection_generation,
                    connection_cancel,
                )
            self._ensure_connection_attempt_is_current(
                connection_generation,
                connection_cancel,
            )
            self._prepare_input_reports()
            self._ensure_connection_attempt_is_current(
                connection_generation,
                connection_cancel,
            )
            self._wait_for_any_input_report()
            self._ensure_connection_attempt_is_current(
                connection_generation,
                connection_cancel,
            )
            self._read_joycon_data()
            self._ensure_connection_attempt_is_current(
                connection_generation,
                connection_cancel,
            )
            self._gyro_shutdown_supported = False
            gyro_shutdown = self._gyro_shutdown
            if gyro_shutdown:
                self._gyro_shutdown_supported = self._has_lsm6ds3_imu()
                self._ensure_connection_attempt_is_current(connection_generation, connection_cancel)
            self._gyro_shutdown_checked = gyro_shutdown
            self._setup_sensors()
            self._ensure_connection_attempt_is_current(
                connection_generation,
                connection_cancel,
            )
            self._was_state_initialized = True
        except Exception:
            self._close()
            raise

    def _open(self, vendor_id, product_id, serial):
        try:
            if hasattr(hid, "device"):  # hidapi
                _joycon_device = hid.device()
                _joycon_device.open(vendor_id, product_id, serial)
            elif hasattr(hid, "Device"):  # hid
                _joycon_device = hid.Device(vendor_id, product_id, serial)
            else:
                raise ValueError("Unrecognized HID library implementation. Supported libraries: hidapi or hid")
        except OSError as e:
            raise OSError('JoyCon connection failed') from e
        return _joycon_device

    def _close(self):
        with self._connection_lifecycle_lock:
            joycon_device = self._joycon_device
            self._joycon_device = None
            if self._accel_reports is not None:
                # Keep the game's scoring request across a HID reconnect.
                self._accel_reports.clear()
            self._imu_enabled = False
            self._imu_ready = False
        if joycon_device:
            joycon_device.close()

    def close(self):
        """Safely closes the connection without fully deleting the object"""
        with self._connection_lifecycle_lock:
            self._closed = True
            self._accel_reports = None
            self._connection_generation += 1
            connection_cancel = self._active_connection_cancel
            if connection_cancel is not None:
                connection_cancel.set()
            self._should_run.clear()
            self.is_connected.clear()
            self._input_reader_gate.set()
            reconnect_future = self._reconnect_future
            joycon_device = self._joycon_device
            self._joycon_device = None

        if reconnect_future and not reconnect_future.done():
            reconnect_future.cancel()
        try:
            if joycon_device:
                joycon_device.close()
        except Exception:
            pass

    def disconnect_device(self):
        """Safely disconnect the device"""
        try:
            # Request controller sleep before closing the HID handle.
            self._write_output_report(b'\x01', b'\x06', b'\x00')
        finally:
            self.close()

    async def reconnect(self):
        """Attempts to reconnect to the JoyCon"""
        try:
            logger.debug("%s %s: reconnecting", id(self), self.serial)
            request_generation = self._get_connection_generation()
            await self._connect(request_generation, allow_reopen=False)
            logger.debug("%s %s: reconnecting done", id(self), self.serial)
            return True
        except ControllerConnectionError as exc:
            logger.debug("%s %s: reconnect failed: %s", id(self), self.serial, exc)
            return False
        except Exception:
            logger.exception("%s %s: reconnect failed", id(self), self.serial)
            return False

    def _schedule_reconnect_from_reader(self):
        with self._connection_lifecycle_lock:
            if self._closed or not self._should_run.is_set():
                return
            if self._reconnect_future and not self._reconnect_future.done():
                return
            if not self._loop or self._loop.is_closed():
                logger.debug("%s: cannot schedule reconnect; event loop is unavailable", self.serial)
                return
            self._reconnect_future = asyncio.run_coroutine_threadsafe(
                self.reconnect(),
                self._loop,
            )

    def _wait_for_input_reader(self):
        with self._input_reader_lock:
            # A report published before pausing must not satisfy the new connection.
            self.is_connected.clear()
            self._input_report_deadline = None

    def _run_input_reader(self):
        next_mode_restore = 0
        while self._should_run.is_set():
            if not self._input_reader_gate.wait(self._INPUT_READ_TIMEOUT_MS / 1000):
                continue
            with self._input_reader_lock:
                if not self._input_reader_gate.is_set() or not self._should_run.is_set():
                    continue
                try:
                    if not self._joycon_device:
                        self._schedule_reconnect_from_reader()
                    else:
                        self._apply_pending_motion_settings()
                        report = self._read_input_report()
                        if report is None:
                            raise OSError("joycon_device is None!")
                        if not self._input_reader_gate.is_set() or not self._should_run.is_set():
                            continue
                        # Basic reports omit motion; restore full mode if it changes after setup.
                        if report and report[0] == 0x3F and time.monotonic() >= next_mode_restore:
                            if next_mode_restore == 0:
                                logger.warning("%s: Basic input reports received; restoring full mode", self.serial)
                            self._setup_sensors()
                            next_mode_restore = time.monotonic() + self._subcommand_resend_interval

                        self._publish_input_report(report)
                        if (
                            self._input_report_deadline is not None
                            and time.monotonic() >= self._input_report_deadline
                        ):
                            raise TimeoutError(
                                f"No valid full input report for {self._input_report_timeout:.1f}s"
                            )
                        if report and report[0] == 0x30:
                            next_mode_restore = 0
                        continue
                except OSError:
                    logger.exception("%s %s: connection lost to hid device", id(self), self.serial)
                    self.is_connected.clear()
                    try:
                        self._close()
                    except Exception:
                        logger.debug("%s: error closing device after read failure", self.serial, exc_info=True)
                except Exception:
                    logger.exception("%s %s: Unexpected error in input report:", id(self), self.serial)
            time.sleep(self.reconnect_timeout)
        self._input_reader_thread = None

    def _read_input_report(self) -> bytes:
        if self._joycon_device:
            return bytes(self._joycon_device.read(
                max_length=self._INPUT_REPORT_SIZE, timeout_ms=self._INPUT_READ_TIMEOUT_MS
            ))

    def _publish_input_report(self, report):
        if len(report) < self._INPUT_REPORT_SIZE or report[0] != 0x30:
            return

        with self._connection_lifecycle_lock:
            if self._closed or not self._should_run.is_set():
                return
            self._input_report = report
            self._input_report_deadline = time.monotonic() + self._input_report_timeout
            if self._accel_reports is not None and self._imu_enabled:
                if not self._imu_ready:
                    # The first reports after wake can contain empty IMU samples.
                    self._imu_ready = all(any(report[offset:offset + 6]) for offset in (13, 25, 37))
                if self._imu_ready:
                    self._accel_reports.append(report)
            self.is_connected.set()
            input_hooks = tuple(self._input_hooks)

        for callback in input_hooks:
            callback(self)

    def _write_output_report(self, command, subcommand, argument):
        device = self._joycon_device
        if not device:
            logger.debug(
                "%s: Wanted to write output report, but JoyCon is not connected",
                self.serial,
            )
            return

        packet_number = self._packet_number.to_bytes(1, byteorder='little')
        if command == b'\x10':
            report = b''.join([command, packet_number, self._rumble_data])
            expected_report_size = self._BASIC_OUTPUT_REPORT_SIZE
        else:
            report = b''.join([
                command,
                packet_number,
                self._rumble_data,
                subcommand,
                argument,
            ])
            expected_report_size = (
                self._COMMAND_OUTPUT_REPORT_SIZE
                if command == b'\x01'
                else len(report)
            )

        if len(report) > expected_report_size:
            raise ValueError(
                f"Output report {command.hex()} is {len(report)} bytes, "
                f"expected at most {expected_report_size}"
            )

        report = report.ljust(expected_report_size, b'\x00')
        if logger.isEnabledFor(logging.DEBUG):
            logger.debug(
                "%s: JoyCon writing output report report_id=%s len=%s is_with_rumble=%s",
                self.serial, command.hex(), len(report), self._rumble_data != JoyCon._RUMBLE_DATA,
            )
        bytes_written = device.write(report)
        # Windows HIDAPI can return the padded report length for short payloads.
        if bytes_written is not None and bytes_written < len(report):
            error = None
            if hasattr(device, "error"):
                try:
                    error = device.error()
                except Exception:
                    error = None
            raise OSError(
                f"{self.serial}: HID write returned {bytes_written}, "
                f"expected at least {len(report)} bytes; hid_error={error}"
            )
        self._packet_number = (self._packet_number + 1) & 0xF

    def _send_subcmd_get_response(
        self,
        subcommand,
        argument,
        timeout=None,
        response_validator=None,
        *, publish_reports=False,
    ) -> tuple[bool, bytes]:
        # Called by setup with the reader paused, or by the reader itself for live settings.
        if timeout is None:
            timeout = self._subcommand_response_timeout

        self._write_output_report(b'\x01', subcommand, argument)

        deadline = time.monotonic() + timeout
        next_resend = time.monotonic() + self._subcommand_resend_interval
        num_attempts = 0
        empty_reports = 0
        seen_report_ids = {}
        seen_subcmd_replies = {}
        while True:
            self._ensure_active_connection_is_not_stopped()
            report = self._read_input_report()
            if publish_reports and report:
                self._publish_input_report(report)
            num_attempts += 1
            now = time.monotonic()
            if now >= deadline:
                raise Exception(
                    f"Timeout reading input report after {timeout:.2f}s/{num_attempts} attempts; "
                    f"empty_reports={empty_reports}; "
                    f"seen_report_ids={seen_report_ids}; "
                    f"seen_subcmd_replies={seen_subcmd_replies}"
                )

            if not report:
                empty_reports += 1
            elif report[0] != 0x21:
                seen_report_ids[report[0]] = seen_report_ids.get(report[0], 0) + 1
            else:
                # The subcommand acknowledgement follows the 13-byte input header.
                response = report[13:]
                if len(response) < 2 or response[1:2] != subcommand:
                    if len(response) >= 2:
                        seen_subcmd_replies[response[1]] = seen_subcmd_replies.get(response[1], 0) + 1
                # Check if response is valid for our request or some "stale" response for other request
                elif response_validator and not response_validator(response):
                    if logger.isEnabledFor(logging.DEBUG):
                        logger.debug(
                            "%s: ignoring stale subcommand response for %s: %s",
                            self.serial, subcommand.hex(), private_log_value(response.hex()),
                        )
                else:
                    return response[0] & 0x80, response  # (ack, data)

            if now >= next_resend:
                self._write_output_report(b'\x01', subcommand, argument)
                next_resend = now + self._subcommand_resend_interval

    def _wait_for_any_input_report(self):
        empty_reports = 0
        for _ in range(self._first_report_attempts):
            self._ensure_active_connection_is_not_stopped()
            report = self._read_input_report()
            if not report:
                empty_reports += 1
                continue
            return report

        raise ControllerConnectionError(
            f"{id(self)} {self.serial}: no input reports after full-mode setup; "
            f"empty_reports={empty_reports}"
        )

    def _prepare_input_reports(self):
        """Switch sends this after every connection, then asks for full report mode.

        Full mode is required before SPI reads reliably return input report 0x21.
        """
        self._write_output_report(b'\x01', b'\x08', b'\x00')
        time.sleep(0.02)
        self._write_output_report(b'\x01', b'\x03', b'\x30')
        time.sleep(0.02)

    def _spi_flash_read(self, address, size) -> bytes:
        assert size <= 0x1d
        argument = address.to_bytes(4, "little") + size.to_bytes(1, "little")

        def is_matching_spi_flash_read_response(response):
            return len(response) >= size + 7 and response[2:7] == argument

        ack, report = self._send_subcmd_get_response(
            b'\x10',
            argument,
            response_validator=is_matching_spi_flash_read_response,
        )
        if not ack:
            raise OSError(f"After SPI read @ {address:#06x}: got NACK")

        if report[:2] != b'\x90\x10':
            raise OSError(f"Something else than the expected ACK was received! {report}")
        assert report[2:7] == argument, (report[2:5], argument)

        return report[7:size + 7]

    def _read_joycon_data(self):
        try:
            color_data = self._spi_flash_read(0x6050, 12 if self.is_pro() else 6)
            if len(color_data) < 6:
                raise ValueError("Incomplete controller color data")
            self.color_body = tuple(color_data[:3])
            self.color_btn = tuple(color_data[3:6])
            if self.is_pro():
                left = tuple(color_data[6:9])
                right = tuple(color_data[9:12])
                self.color_grip_left = left if len(left) == 3 and left != (255, 255, 255) else None
                self.color_grip_right = right if len(right) == 3 and right != (255, 255, 255) else None
        except Exception:
            logger.warning("%s: Error reading JoyCon colors; using defaults", self.serial)
            logger.debug("%s: Error reading JoyCon colors", self.serial, exc_info=True)

        self._set_default_stick_calibration()
        stick_sides = ("left", "right") if self.is_pro() else (
            "left" if self.is_left() else "right",
        )
        for side in stick_sides:
            try:
                self.stick_cal[side] = self._read_stick_calibration_data(side)
            except Exception:
                logger.warning("%s: Error reading %s stick calibration; using defaults", self.serial, side)
                logger.debug("%s: Error reading stick calibration data", self.serial, exc_info=True)

            try:
                buf = self._spi_flash_read(0x6086 if side == "left" else 0x6098, 16)
                self.deadzone[side] = (buf[4] << 8) & 0xF00 | buf[3]
            except Exception:
                logger.warning("%s: Error reading stick device parameters; using defaults", self.serial)
                logger.debug("%s: Error reading stick device parameters", self.serial, exc_info=True)

        try:
            # user IMU data
            if self._spi_flash_read(0x8026, 2) == b"\xB2\xA1":
                imu_cal = self._spi_flash_read(0x8028, 24)
            # factory IMU data
            else:
                imu_cal = self._spi_flash_read(0x6020, 24)

            self.set_accel_calibration((
                self._to_int16le_from_2bytes(imu_cal[0], imu_cal[1]),
                self._to_int16le_from_2bytes(imu_cal[2], imu_cal[3]),
                self._to_int16le_from_2bytes(imu_cal[4], imu_cal[5]),
            ), (
                self._to_int16le_from_2bytes(imu_cal[6], imu_cal[7]),
                self._to_int16le_from_2bytes(imu_cal[8], imu_cal[9]),
                self._to_int16le_from_2bytes(imu_cal[10], imu_cal[11]),
            ))
        except Exception:
            self._set_default_accel_calibration()
            logger.warning("%s: Error reading IMU calibration data; using defaults", self.serial)
            logger.debug("%s: Error reading IMU calibration data", self.serial, exc_info=True)

    def _read_stick_calibration_data(self, side):
        is_left = side == "left"
        user_stick_cal_addr = 0x8012 if is_left else 0x801D
        use_user_data = False
        buf = None
        try:
            if self._spi_flash_read(user_stick_cal_addr - 2, 2) == b"\xB2\xA1":
                buf = self._spi_flash_read(user_stick_cal_addr, 9)
                use_user_data = True
        except Exception:
            logger.warning("%s: Error reading user stick calibration data", self.serial)
            logger.debug("%s: Error reading user stick calibration data", self.serial, exc_info=True)

        try:
            if not use_user_data:
                factory_stick_cal_addr = 0x603D if is_left else 0x6046
                buf = self._spi_flash_read(factory_stick_cal_addr, 9)
        except Exception:
            logger.warning("%s: Error reading factory stick calibration data", self.serial)
            logger.debug("%s: Error reading factory stick calibration data", self.serial, exc_info=True)

        if buf is None:
            return self.stick_cal[side]

        if len(buf) != 9 or buf == b"\xFF" * 9:
            raise ValueError("Invalid stick calibration data")
        stick_cal = [0] * 6

        # X Axis Max above center
        stick_cal[0 if is_left else 2] = (buf[1] << 8) & 0xF00 | buf[0]
        # Y Axis Max above center
        stick_cal[1 if is_left else 3] = (buf[2] << 4) | (buf[1] >> 4)
        # X Axis Center
        stick_cal[2 if is_left else 4] = (buf[4] << 8) & 0xF00 | buf[3]
        # Y Axis Center
        stick_cal[3 if is_left else 5] = (buf[5] << 4) | (buf[4] >> 4)
        # X Axis Min below center
        stick_cal[4 if is_left else 0] = (buf[7] << 8) & 0xF00 | buf[6]
        # Y Axis Min below center
        stick_cal[5 if is_left else 1] = (buf[8] << 4) | (buf[7] >> 4)
        if any(value <= 0 for value in stick_cal):
            raise ValueError("Invalid stick calibration range")
        return stick_cal

    def _set_default_stick_calibration(self):
        # Some third-party or half-awake JoyCons do not return calibration data.
        # Use measured fallback values so the controller can still initialize.
        self.stick_cal = {
            "left": [1066, 807, 1943, 2377, 956, 1014],
            "right": [1029, 1022, 2176, 1618, 936, 821],
        }
        if self.is_pro():
            # Match hid-nintendo's fallback center (2000) and range (500–3500).
            self.stick_cal = {
                side: [1500, 1500, 2000, 2000, 1500, 1500]
                for side in ("left", "right")
            }

    def _has_lsm6ds3_imu(self, *, publish_reports=False):
        try:
            ack, reply = self._send_subcmd_get_response(
                b'\x43', b'\x0f\x01', timeout=self._subcommand_resend_interval,
                publish_reports=publish_reports,
            )
        except (ControllerConnectionError, OSError):
            raise
        except Exception:
            logger.debug("%s: IMU identification failed", self.serial, exc_info=True)
            return False
        return bool(ack and reply.startswith(b'\xc0\x43\x0f\x01\x69'))

    def get_motion_settings(self):
        return {"idle_imu_shutdown": self._idle_imu_shutdown, "gyro_shutdown": self._gyro_shutdown}

    def configure_motion(self, *, idle_imu_shutdown, gyro_shutdown):
        self._idle_imu_shutdown = idle_imu_shutdown
        self._gyro_shutdown = gyro_shutdown

    @property
    def gyro_shutdown_available(self):
        return self._gyro_shutdown_supported

    @property
    def _needs_motion(self):
        return self._accel_reports is not None or not self._idle_imu_shutdown

    @property
    def motion_settings_applied(self):
        return (self._gyro_shutdown_checked == self._gyro_shutdown
                and self._imu_enabled == self._needs_motion)

    def _apply_pending_motion_settings(self):
        gyro_shutdown = self._gyro_shutdown
        if gyro_shutdown != self._gyro_shutdown_checked:
            supported = gyro_shutdown and self._has_lsm6ds3_imu(publish_reports=True)
            if self._imu_enabled and (supported or self._gyro_shutdown_supported):
                self._write_output_report(
                    b'\x01', b'\x42', b'\x11\x01' + (b'\x0c' if supported else b'\x5c'),
                )
            self._gyro_shutdown_supported = supported
            self._gyro_shutdown_checked = gyro_shutdown
        needs_motion = self._needs_motion
        if needs_motion != self._imu_enabled:
            self._set_imu_enabled(needs_motion)

    def _set_imu_enabled(self, enabled):
        self._write_output_report(b'\x01', b'\x40', bytes([enabled]))
        if enabled:
            time.sleep(0.02)
            # Calibration assumes +/-8 g. Restore it after enabling the IMU.
            # https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/master/bluetooth_hid_subcommands_notes.md#subcommand-0x41-set-imu-sensitivity
            # +/-2000 dps, +/-8 g, 208 Hz gyro, 100 Hz accelerometer filter.
            self._write_output_report(b'\x01', b'\x41', b'\x03\x00\x01\x01')
            if self._gyro_shutdown_supported:
                time.sleep(0.02)
                # Clear the gyro data rate in CTRL2_G, preserving the ±2000 dps range bits.
                self._write_output_report(b'\x01', b'\x42', b'\x11\x01\x0c')
        self._imu_enabled = enabled
        self._imu_ready = False

    def _setup_sensors(self):
        logger.debug("%s: _setup_sensors", self.serial)
        self._set_imu_enabled(self._needs_motion)
        time.sleep(0.02)
        self._write_output_report(b'\x01', b'\x48', b'\x01')
        time.sleep(0.02)
        # Change format of input report
        self._write_output_report(b'\x01', b'\x03', b'\x30')
        # A disconnect can change the requested LEDs while the device is offline.
        self._write_output_report(
            b'\x01', b'\x30', self._player_lamp_pattern.to_bytes(1, byteorder='little'))
        logger.debug("%s: _setup_sensors done", self.serial)

    @staticmethod
    def _to_int16le_from_2bytes(hbytebe, lbytebe):
        uint16le = (lbytebe << 8) | hbytebe
        int16le = uint16le if uint16le < 32768 else uint16le - 65536
        return int16le

    def _get_nbit_from_input_report(self, offset_byte, offset_bit, nbit):
        byte = self._input_report[offset_byte]
        return (byte >> offset_bit) & ((1 << nbit) - 1)

    def __del__(self):
        self._should_run.clear()
        self._close()

    def _set_default_accel_calibration(self):
        # Zero offsets and nominal +/-8 g sensitivity (0x4000) give 4096 raw counts per g.
        # https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/master/imu_sensor_notes.md#accelerometer-calibrated---acceleration-in-g
        self.set_accel_calibration((0, 0, 0), (16384, 16384, 16384))

    def set_accel_calibration(self, offset_xyz=None, coeff_xyz=None):
        if offset_xyz and coeff_xyz:
            self._ACCEL_OFFSET_X, self._ACCEL_OFFSET_Y, self._ACCEL_OFFSET_Z = offset_xyz

            cx, cy, cz = coeff_xyz
            self._ACCEL_COEFF_X = (1.0 / (cx - self._ACCEL_OFFSET_X)) * 4.0
            self._ACCEL_COEFF_Y = (1.0 / (cy - self._ACCEL_OFFSET_Y)) * 4.0
            self._ACCEL_COEFF_Z = (1.0 / (cz - self._ACCEL_OFFSET_Z)) * 4.0

    def get_actual_stick_value(self, pre_cal, orientation, side):  # X/Horizontal = 0, Y/Vertical = 1
        stick_cal = self.stick_cal[side]
        diff = pre_cal - stick_cal[2 + orientation]
        if (abs(diff) < self.deadzone[side]):
            return 0
        elif diff > 0:  # Axis is above center
            return diff / stick_cal[orientation]
        else:
            return diff / stick_cal[4 + orientation]

    def register_update_hook(self, callback):
        self._input_hooks.append(callback)
        return callback  # this makes it so you could use it as a decorator

    def is_left(self):
        return self.product_id == JOYCON_L_PRODUCT_ID

    def is_right(self):
        return self.product_id == JOYCON_R_PRODUCT_ID

    def is_pro(self):
        return self.product_id == JOYCON_PRO_PRODUCT_ID

    def get_battery_charging(self):
        return self._get_nbit_from_input_report(2, 4, 1)

    def get_battery_level(self):
        return self._get_nbit_from_input_report(2, 5, 3)

    def get_button_y(self):
        return self._get_nbit_from_input_report(3, 0, 1)

    def get_button_x(self):
        return self._get_nbit_from_input_report(3, 1, 1)

    def get_button_b(self):
        return self._get_nbit_from_input_report(3, 2, 1)

    def get_button_a(self):
        return self._get_nbit_from_input_report(3, 3, 1)

    def get_button_right_sr(self):
        return self._get_nbit_from_input_report(3, 4, 1)

    def get_button_right_sl(self):
        return self._get_nbit_from_input_report(3, 5, 1)

    def get_button_r(self):
        return self._get_nbit_from_input_report(3, 6, 1)

    def get_button_zr(self):
        return self._get_nbit_from_input_report(3, 7, 1)

    def get_button_minus(self):
        return self._get_nbit_from_input_report(4, 0, 1)

    def get_button_plus(self):
        return self._get_nbit_from_input_report(4, 1, 1)

    def get_button_r_stick(self):
        return self._get_nbit_from_input_report(4, 2, 1)

    def get_button_l_stick(self):
        return self._get_nbit_from_input_report(4, 3, 1)

    def get_button_home(self):
        return self._get_nbit_from_input_report(4, 4, 1)

    def get_button_capture(self):
        return self._get_nbit_from_input_report(4, 5, 1)

    def get_button_charging_grip(self):
        return self._get_nbit_from_input_report(4, 7, 1)

    def get_button_down(self):
        return self._get_nbit_from_input_report(5, 0, 1)

    def get_button_up(self):
        return self._get_nbit_from_input_report(5, 1, 1)

    def get_button_right(self):
        return self._get_nbit_from_input_report(5, 2, 1)

    def get_button_left(self):
        return self._get_nbit_from_input_report(5, 3, 1)

    def get_button_left_sr(self):
        return self._get_nbit_from_input_report(5, 4, 1)

    def get_button_left_sl(self):
        return self._get_nbit_from_input_report(5, 5, 1)

    def get_button_l(self):
        return self._get_nbit_from_input_report(5, 6, 1)

    def get_button_zl(self):
        return self._get_nbit_from_input_report(5, 7, 1)

    def get_stick_left_horizontal(self):
        if not (self.is_left() or self.is_pro()):
            return 0

        pre_cal = self._get_nbit_from_input_report(6, 0, 8) \
            | (self._get_nbit_from_input_report(7, 0, 4) << 8)
        return self.get_actual_stick_value(pre_cal, 0, "left")

    def get_stick_left_vertical(self):
        if not (self.is_left() or self.is_pro()):
            return 0

        pre_cal = self._get_nbit_from_input_report(7, 4, 4) \
            | (self._get_nbit_from_input_report(8, 0, 8) << 4)
        return self.get_actual_stick_value(pre_cal, 1, "left")

    def get_stick_right_horizontal(self):
        if self.is_left():
            return 0

        pre_cal = self._get_nbit_from_input_report(9, 0, 8) \
            | (self._get_nbit_from_input_report(10, 0, 4) << 8)
        return self.get_actual_stick_value(pre_cal, 0, "right")

    def get_stick_right_vertical(self):
        if self.is_left():
            return 0

        pre_cal = self._get_nbit_from_input_report(10, 4, 4) \
            | (self._get_nbit_from_input_report(11, 0, 8) << 4)
        return self.get_actual_stick_value(pre_cal, 1, "right")

    def set_accel_collection(self, enabled):
        with self._connection_lifecycle_lock:
            self._accel_reports = [] if enabled else None

    def get_accel_events(self):
        """Drain received motion reports without consuming the status snapshot."""
        with self._connection_lifecycle_lock:
            if self._accel_reports is None:
                return []
            reports, self._accel_reports = self._accel_reports, []
        return [sample for report in reports for sample in self.get_accels(report)]

    def get_accels(self, input_report=None):
        if not input_report:
            input_report = self._input_report
        if len(input_report) < _ACCEL_SAMPLE_OFFSETS[-1] + _ACCEL_SAMPLE.size:
            raise IndexError("Incomplete accelerometer report")

        sign = 1 if self.is_left() else -1
        accels = []
        for offset in _ACCEL_SAMPLE_OFFSETS:
            x, y, z = _ACCEL_SAMPLE.unpack_from(input_report, offset)
            accels.append((x * self._ACCEL_COEFF_X, y * self._ACCEL_COEFF_Y * sign,
                           z * self._ACCEL_COEFF_Z * sign))

        return accels

    def get_accel_x(self, input_report=None, sample_idx=0):
        if not input_report:
            input_report = self._input_report

        if sample_idx not in (0, 1, 2):
            raise IndexError('sample_idx should be between 0 and 2')
        data = self._to_int16le_from_2bytes(
            input_report[13 + sample_idx * 12],
            input_report[14 + sample_idx * 12])
        return data * self._ACCEL_COEFF_X

    def get_accel_y(self, input_report=None, sample_idx=0):
        if not input_report:
            input_report = self._input_report

        if sample_idx not in (0, 1, 2):
            raise IndexError('sample_idx should be between 0 and 2')
        data = self._to_int16le_from_2bytes(
            input_report[15 + sample_idx * 12],
            input_report[16 + sample_idx * 12])
        return data * self._ACCEL_COEFF_Y * (1 if self.is_left() else -1)

    def get_accel_z(self, input_report=None, sample_idx=0):
        if not input_report:
            input_report = self._input_report

        if sample_idx not in (0, 1, 2):
            raise IndexError('sample_idx should be between 0 and 2')
        data = self._to_int16le_from_2bytes(
            input_report[17 + sample_idx * 12],
            input_report[18 + sample_idx * 12])
        return data * self._ACCEL_COEFF_Z * (1 if self.is_left() else -1)

    def get_status(self) -> dict:
        return {
            "battery": {
                "charging": self.get_battery_charging(),
                "level": self.get_battery_level(),
            },
            "buttons": {
                "right": {
                    "y": self.get_button_y(),
                    "x": self.get_button_x(),
                    "b": self.get_button_b(),
                    "a": self.get_button_a(),
                    "sr": self.get_button_right_sr(),
                    "sl": self.get_button_right_sl(),
                    "r": self.get_button_r(),
                    "zr": self.get_button_zr(),
                },
                "shared": {
                    "minus": self.get_button_minus(),
                    "plus": self.get_button_plus(),
                    "r-stick": self.get_button_r_stick(),
                    "l-stick": self.get_button_l_stick(),
                    "home": self.get_button_home(),
                    "capture": self.get_button_capture(),
                    "charging-grip": self.get_button_charging_grip(),
                },
                "left": {
                    "down": self.get_button_down(),
                    "up": self.get_button_up(),
                    "right": self.get_button_right(),
                    "left": self.get_button_left(),
                    "sr": self.get_button_left_sr(),
                    "sl": self.get_button_left_sl(),
                    "l": self.get_button_l(),
                    "zl": self.get_button_zl(),
                }
            },
            "analog-sticks": {
                "left": {
                    "horizontal": self.get_stick_left_horizontal(),
                    "vertical": self.get_stick_left_vertical(),
                },
                "right": {
                    "horizontal": self.get_stick_right_horizontal(),
                    "vertical": self.get_stick_right_vertical(),
                },
            },
            "accel": self.get_accels(),
        }

    def encode_rumble_data(self, frequency=320.0, amplitude=0.0):
        """Encode both actuators, clamping each frequency band and amplitude to safe ranges."""
        if not math.isfinite(frequency) or not math.isfinite(amplitude):
            raise ValueError("Rumble frequency and amplitude must be finite")
        amplitude = max(0.0, min(1.0, amplitude))
        # Encoding and amplitude table: https://github.com/dekuNukem/Nintendo_Switch_Reverse_Engineering/blob/master/rumble_data_table.md
        if amplitude <= 0.117471:
            # The reference has no low-amplitude formula; use its published values.
            low_amplitudes = (
                0.0, 0.007843, 0.011823, 0.014061, 0.016720, 0.019885,
                0.023648, 0.028123, 0.033442, 0.039771, 0.047296,
                0.056246, 0.066886, 0.079542, 0.094592, 0.112491, 0.117471,
            )
            amp_encoded = min(range(len(low_amplitudes)), key=lambda i: abs(low_amplitudes[i] - amplitude))
        elif amplitude < 0.229908:
            amp_encoded = round(math.log2(amplitude * 17.0) * 16.0)
        else:
            amp_encoded = round(math.log2(amplitude * 8.7) * 32.0)
        amp_encoded = max(0, min(100, amp_encoded))
        if amp_encoded == 0:
            return self._RUMBLE_DATA

        frequency = max(40.875885, min(1252.572266, frequency))
        freq_encoded = round(math.log2(frequency / 10.0) * 32.0)
        high_frequency = (max(0x61, min(0xDF, freq_encoded)) - 0x60) * 4
        low_frequency = max(0x41, min(0xBF, freq_encoded)) - 0x40
        actuator = bytes([
            high_frequency & 0xFF,
            (amp_encoded << 1) | (high_frequency >> 8),
            low_frequency | ((amp_encoded & 1) << 7),
            0x40 + (amp_encoded >> 1),
        ])
        return actuator * 2

    @property
    def rumble_enabled(self):
        return self._rumble_enabled

    @rumble_enabled.setter
    def rumble_enabled(self, enabled):
        if not enabled:
            self.stop_rumble()
        self._rumble_enabled = enabled

    def rumble(self, frequency=320.0, amplitude=0.0):
        """Send a rumble effect to the JoyCon.
        
        Args:
            frequency (float): Frequency in Hz (40.875885-1252.572266)
            amplitude (float): Amplitude from 0.0 to 1.0
        """
        logger.debug("JoyCon rumble: %s %s %s", self.rumble_enabled, frequency, amplitude)
        if not self.rumble_enabled:
            return

        self._rumble_data = self.encode_rumble_data(frequency, amplitude)
        # Report 0x10 carries rumble without a subcommand.
        self._write_output_report(b'\x10', b'\x00', b'\x00')

    def rumble_two_band(self, low_frequency, low_amplitude, high_frequency, high_amplitude):
        """Send independent low and high bands using the same safe encoder."""
        if not self.rumble_enabled:
            return
        low = self.encode_rumble_data(low_frequency, low_amplitude)
        high = self.encode_rumble_data(high_frequency, high_amplitude)
        self._rumble_data = (high[:2] + low[2:4]) * 2
        self._write_output_report(b'\x10', b'\x00', b'\x00')

    def stop_rumble(self):
        """Stop any active rumble effect"""
        self._rumble_data = self._RUMBLE_DATA
        self._write_output_report(b'\x10', b'\x00', b'\x00')

    def set_player_lamp_on(self, on_pattern: int):
        self.set_player_lamp(on_pattern & 0xF)

    def set_player_lamp_flashing(self, flashing_pattern: int):
        self.set_player_lamp((flashing_pattern & 0xF) << 4)

    def set_player_lamp(self, pattern: int):
        logger.debug("%s %s: set_player_lamp %s", id(self), self.serial, pattern)
        argument = pattern.to_bytes(1, byteorder='little')
        self._player_lamp_pattern = pattern
        self._write_output_report(
            b'\x01', b'\x30',
            argument)
