import argparse
import asyncio
import json
import logging
import mimetypes
import os
import re
import sys
from collections import defaultdict
from contextlib import nullcontext
from functools import partial
from multiprocessing import freeze_support
from urllib.parse import urlparse

if __name__ == "__main__":
    # Give direct launches a clear error before importing dependencies.
    if sys.version_info < (3, 14):  # noqa: UP036
        sys.exit("JoyDance requires Python 3.14 or newer.")
    # Frozen scoring workers must branch off before importing the web server.
    freeze_support()

import aiohttp
from aiohttp import WSMsgType, web

from joydance import app_keys
from joydance.config_handler import PAIRING_RULES, ConfigHandler, get_config_paths, normalize_pairing_code
from joydance.constants import (
    BASE_CONTROLLER_STATE_INFO,
    JOYDANCE_VERSION,
    PairingMethod,
    PairingState,
    WsCommand,
)
from joydance.controllers import update_controllers_list
from joydance.games.discovery import discover_consoles
from joydance.games.factory import create_game
from joydance.games.jdnow import web as jdnow_web
from joydance.games.jdnow.assets import JDNowAssets
from joydance.games.jdnow.game import EMPTY_SONG_SEARCH, JustDanceGameNow
from joydance.games.jdnow.signin import run_sign_in_window
from joydance.games.jdnow.workers import JDNowScoringWorkers
from joydance.logging_utils import configure_logging, private_log_value
from joydance.utils.network import normalize_console_url

logging.getLogger("asyncio").setLevel(logging.WARNING)
logger = logging.getLogger("dance")


def handle_task_exception(task):
    """Callback to handle exceptions in background tasks."""
    try:
        task.result()
    except asyncio.CancelledError:
        pass  # Task cancellation is expected
    except Exception as e:
        logger.error("Unhandled exception in background task: %s", e, exc_info=True)


CONFIG_PATHS = get_config_paths(__file__)
WEB_PORT = 32623
PC_RECONNECT_TIMEOUT = 30
PC_CONNECTION_CHECK_INTERVAL = 0.25


async def update_controllers_info(app: web.Application):
    await update_controllers_list(
        app[app_keys.CONTROLLERS],
        get_controller_settings=app[app_keys.CONFIG_HANDLER].get_controller_settings,
    )
    controllers_info = []
    for controller in tuple(app[app_keys.CONTROLLERS].values()):
        serial = controller.serial
        try:
            if serial not in app[app_keys.GAME_CONNECTIONS]:
                # Add base info fields for controllers that are not connected yet
                controller_info = BASE_CONTROLLER_STATE_INFO.copy()
                controller_info.update(await controller.get_state())
            else:
                controller_info = await app[app_keys.GAME_CONNECTIONS][serial].get_state()

            if app[app_keys.CONTROLLERS].get(serial) is controller:
                app[app_keys.CONTROLLERS_INFO][serial].update(controller_info)
                controllers_info.append((controller, controller_info))
        except Exception as e:
            logger.error("Error initializing %s %s: %s", type(controller).__name__, controller.serial, e, exc_info=True)
            continue

    current = [
        (controller, info)
        for controller, info in controllers_info
        if app[app_keys.CONTROLLERS].get(controller.serial) is controller
    ]
    guest_states = jdnow_web.guest_states(app, [info["serial"] for _, info in current])
    for controller, info in current:
        serial = info["serial"]
        info["pc_reconnecting"] = not controller.is_connected()
        info.update(guest_states[serial])
        app[app_keys.CONTROLLERS_INFO][serial].update(guest_states[serial], pc_reconnecting=info["pc_reconnecting"])
    return sorted((info for _, info in current), key=lambda x: (x["name"], x["color"], x["serial"]))


async def connect_controller(app: web.Application, ws, data) -> None:
    scoring_workers = app.get(app_keys.JDNOW_SCORING_WORKERS)

    def save_jdnow_guest(player_id, name):
        if app[app_keys.GAME_CONNECTIONS].get(serial) is game_connection:
            jdnow_web.require_available_guest(app, serial, player_id)
            config_handler.save_jdnow_player_id(serial, player_id, name)

    async def on_joydance_state_changed(serial, update_dict):
        try:
            if app[app_keys.GAME_CONNECTIONS].get(serial) is not game_connection:
                return
            app[app_keys.CONTROLLERS_INFO][serial].update(update_dict)
            state = update_dict.get("state")
            if is_jdnow:
                if scoring_workers is not None and state == PairingState.CONNECTED.value:
                    scoring_workers.prepare(
                        sum(
                            game.is_connected
                            for game in app[app_keys.GAME_CONNECTIONS].values()
                            if isinstance(game, JustDanceGameNow)
                        )
                    )
                await jdnow_web.broadcast_guest_changes(app, ws_broadcast_response, excluding=serial)
            if app[app_keys.GAME_CONNECTIONS].get(serial) is not game_connection:
                return
            await ws_broadcast_response(app, WsCommand.UPDATE_CONTROLLER_STATE, app[app_keys.CONTROLLERS_INFO][serial])
            if state is not None and (
                state == PairingState.DISCONNECTED.value or state >= PairingState.ERROR_CONTROLLER.value
            ):
                await ws_broadcast_response(app, WsCommand.HIDE_SEARCH, {"serial": serial})
        except Exception as e:
            logger.error("Error in on_joydance_state_changed: %s", e, exc_info=True)

    async def on_game_message(message):
        try:
            __class = message.get("__class")
            if __class == "JD_OpenPhoneKeyboard_ConsoleCommandData":
                await ws_broadcast_response(
                    app,
                    WsCommand.SHOW_SEARCH,
                    {
                        "serial": serial,
                        "isPassword": bool(message.get("isPassword")),
                    },
                )
            elif __class in {"JD_CancelKeyboard_ConsoleCommandData", "JD_ClosePopup_ConsoleCommandData"} or (
                __class == "JD_PhoneUiSetupData"
                and message.get("isPopup")
                and isinstance(message.get("setupData"), dict)
            ):
                await ws_broadcast_response(app, WsCommand.HIDE_SEARCH, {"serial": serial})
        except Exception as e:
            logger.error("Error in on_game_message: %s", e, exc_info=True)

    try:
        logger.debug("connect_controller: %s", data)

        serial = data["controller_serial"]
        controller = app[app_keys.CONTROLLERS][serial]

        pairing_method = data["pairing_method"]
        is_jdnow = pairing_method == PairingMethod.JDNOW
        host_ip_addr = data["host_ip_addr"]
        console_ip_addr = data["console_ip_addr"]
        pairing_code = data["pairing_code"]
        console_options = {}
        if data.get("console_url") is not None:
            if pairing_method != PairingMethod.OLD:
                raise ValueError("Discovered addresses are only used for legacy connections.")
            console_url = normalize_console_url(data["console_url"])
            if urlparse(console_url).hostname != console_ip_addr:
                raise ValueError("Discovered address does not match the console IP.")
            console_options["console_url"] = console_url

        config_handler = app[app_keys.CONFIG_HANDLER]
        is_valid, error_msg = config_handler.validate_config_with_error(data)
        if not is_valid:
            logger.error("Configuration validation failed: %s", error_msg)
            raise ValueError(f"Configuration validation failed: {error_msg}")
        pairing_code = normalize_pairing_code(pairing_code, pairing_method)
        uses_pairing_code = PAIRING_RULES["methods"][pairing_method]["code"] is not None
        async with app[app_keys.CONNECTION_LOCKS][serial]:
            if app[app_keys.CONTROLLERS].get(serial) is not controller:
                raise ValueError("Controller was removed.")
            if is_jdnow:
                player_id = config_handler.get_jdnow_player_id(serial, data.get("jdnow_guest"))
                jdnow_web.require_available_guest(app, serial, player_id)
                console_options["player_id"] = player_id
                console_options["on_guest"] = save_jdnow_guest
                console_options["scoring_workers"] = scoring_workers
                console_options["assets"] = app.get(app_keys.JDNOW_ASSETS)

            game_connection = create_game(
                controller=controller,
                pairing_code=pairing_code,
                host_ip_addr=host_ip_addr,
                console_ip_addr=None if uses_pairing_code else console_ip_addr,
                on_state_changed=on_joydance_state_changed,
                on_game_message=on_game_message,
                pairing_method=pairing_method,
                **console_options,
            )
            logger.debug("%s: connect_controller - created %s instance", serial, type(game_connection).__name__)

            previous_connection = app[app_keys.GAME_CONNECTIONS].get(serial)
            if previous_connection is not None:
                await previous_connection.disconnect(should_reconnect=False)

            guest_lock = app[app_keys.JDNOW_GUEST_LOCK] if is_jdnow else nullcontext()
            async with guest_lock:
                if is_jdnow:
                    jdnow_web.require_available_guest(app, serial, player_id)

                config = config_handler.data.copy()
                config["pairing_code"] = pairing_code
                config["pairing_method"] = pairing_method
                config["host_ip_addr"] = host_ip_addr
                config["console_ip_addr"] = console_ip_addr
                config_handler.data = config

                app[app_keys.CONTROLLERS_INFO].setdefault(serial, {}).update(
                    {
                        "pairing_code": pairing_code if uses_pairing_code else "",
                        "supports_song_search": False,
                        "supports_player_rename": False,
                        "song_search_enabled": False,
                        **EMPTY_SONG_SEARCH,
                        "player_color": None,
                        "additional_message": None,
                        "player_rename_feedback": None,
                    }
                )
                app[app_keys.GAME_CONNECTIONS][serial] = game_connection

                logger.debug("%s: connect_controller - starting pair() task", serial)
                task = await game_connection.start_pair()
            task.add_done_callback(handle_task_exception)
            logger.debug("%s: connect_controller - completed successfully", serial)
    except Exception as e:
        logger.error("Error in connect_controller: %s", e, exc_info=True)
        raise


async def disconnect_controller(app: web.Application, ws, data):
    try:
        logger.debug("disconnect_controller: %s", data)
        serial = data["controller_serial"]
        async with app[app_keys.CONNECTION_LOCKS][serial]:
            if serial not in app[app_keys.GAME_CONNECTIONS]:
                logger.warning("Attempted to disconnect unknown controller: %s", private_log_value(serial))
                return
            joydance = app[app_keys.GAME_CONNECTIONS][serial]
            await joydance.disconnect(should_reconnect=False)
            logger.debug("%s: disconnect_controller - completed successfully", serial)
    except Exception as e:
        logger.error("Error in disconnect_controller: %s", e, exc_info=True)
        raise


async def remove_controller(app: web.Application, serial, *, expired_controller=None):
    if not isinstance(serial, str):
        raise ValueError("Invalid controller.")
    if serial not in app[app_keys.CONTROLLERS]:
        return
    async with app[app_keys.CONNECTION_LOCKS][serial]:
        controller = app[app_keys.CONTROLLERS].get(serial)
        if controller is None or (
            expired_controller is not None and (controller is not expired_controller or controller.is_connected())
        ):
            return
        controller.close()
        game = app[app_keys.GAME_CONNECTIONS].pop(serial, None)
        try:
            if game is not None:
                await game.disconnect(should_reconnect=False)
        finally:
            del app[app_keys.CONTROLLERS][serial]
            app[app_keys.CONTROLLERS_INFO].pop(serial, None)
            await ws_broadcast_response(app, WsCommand.REMOVE_CONTROLLER, {"serial": serial})
            if isinstance(game, JustDanceGameNow):
                await jdnow_web.broadcast_guest_changes(app, ws_broadcast_response)


async def monitor_controller_connections(app: web.Application):
    loop = asyncio.get_running_loop()
    retry_deadlines = {}
    removals = {}

    def finish_removal(controller, task):
        del removals[controller]
        handle_task_exception(task)

    try:
        while True:
            await asyncio.sleep(PC_CONNECTION_CHECK_INTERVAL)
            now = loop.time()
            retrying = {}
            for serial, controller in tuple(app[app_keys.CONTROLLERS].items()):
                if app[app_keys.CONTROLLERS].get(serial) is not controller:
                    continue
                reconnecting = not controller.is_connected()
                if reconnecting:
                    deadline = retry_deadlines.get(controller, now + PC_RECONNECT_TIMEOUT)
                    retrying[controller] = deadline
                    if now >= deadline:
                        if controller not in removals:
                            task = asyncio.create_task(remove_controller(app, serial, expired_controller=controller))
                            removals[controller] = task
                            task.add_done_callback(partial(finish_removal, controller))
                        continue
                elif controller in removals:
                    removals[controller].cancel()
                info = app[app_keys.CONTROLLERS_INFO].get(serial)
                # A list refresh updates its own browser before this watcher can notify the others.
                if info is not None and (controller in retry_deadlines) != reconnecting:
                    info["pc_reconnecting"] = reconnecting
                    await ws_broadcast_response(
                        app, WsCommand.UPDATE_CONTROLLER_STATE, {"serial": serial, "pc_reconnecting": reconnecting}
                    )
            retry_deadlines = retrying
    finally:
        for task in removals.values():
            task.cancel()
        await asyncio.gather(*removals.values(), return_exceptions=True)


async def controller_connection_monitor(app: web.Application):
    task = asyncio.create_task(monitor_controller_connections(app))
    task.add_done_callback(handle_task_exception)
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


def _release_version_key(tag):
    match = re.fullmatch(r"v?([0-9]+)\.([0-9]+)(?:\.([0-9]+))?(?:-(alpha|beta|rc)(?:\.?([0-9]+))?)?", tag)
    if match is None:
        raise ValueError(f"Invalid release version: {tag}")
    major, minor, patch, stage, iteration = match.groups()
    return int(major), int(minor), int(patch or 0), ("alpha", "beta", "rc", None).index(stage), int(iteration or 0)


async def on_startup(app: web.Application):
    # Windows redirects stdout using a legacy encoding that cannot print the banner.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(
        f"""
     ░░  ░░░░░░  ░░    ░░ ░░░░░░   ░░░░░  ░░░    ░░  ░░░░░░ ░░░░░░░
     ▒▒ ▒▒    ▒▒  ▒▒  ▒▒  ▒▒   ▒▒ ▒▒   ▒▒ ▒▒▒▒   ▒▒ ▒▒      ▒▒
     ▒▒ ▒▒    ▒▒   ▒▒▒▒   ▒▒   ▒▒ ▒▒▒▒▒▒▒ ▒▒ ▒▒  ▒▒ ▒▒      ▒▒▒▒▒
▓▓   ▓▓ ▓▓    ▓▓    ▓▓    ▓▓   ▓▓ ▓▓   ▓▓ ▓▓  ▓▓ ▓▓ ▓▓      ▓▓
 █████   ██████     ██    ██████  ██   ██ ██   ████  ██████ ███████

Running version {JOYDANCE_VERSION}"""
    )

    # Indicate where we read/save configs
    loaded_config_path = app[app_keys.LOADED_CONFIG_PATH]
    saved_config_path = app[app_keys.SAVED_CONFIG_PATH]
    if loaded_config_path:
        if loaded_config_path == saved_config_path:
            print("Loading & saving config to:", private_log_value(loaded_config_path, "[path]"))
        else:
            print("Loaded config from:", private_log_value(loaded_config_path, "[path]"))
    if saved_config_path and loaded_config_path != saved_config_path:
        print("Created new config at:", private_log_value(saved_config_path, "[path]"))


async def check_for_updates():
    async def get_latest_tag_from_api_and_compare(api_endpoint: str) -> bool:
        try:
            async with session.get(api_endpoint) as resp:
                if resp.status == 404:
                    return False
                json_body = await resp.json()
                if isinstance(json_body, dict):
                    # parse from latest version
                    latest_tag = json_body["tag_name"]
                else:
                    # parse from list of tags
                    latest_tag = json_body[0]["name"]
                if _release_version_key(latest_tag) > _release_version_key(JOYDANCE_VERSION):
                    latest_version = latest_tag.removeprefix("v")
                    print(
                        "\033[93m{}\033[00m".format(
                            f"Version {latest_version} is available: https://github.com/kzvdar42/joydance"
                        )
                    )
                return True
        except Exception:
            return False

    # Firstly check releases page, then page with tags
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=3)) as session:
        if await get_latest_tag_from_api_and_compare("https://api.github.com/repos/kzvdar42/joydance/releases/latest"):
            return
        if not await get_latest_tag_from_api_and_compare("https://api.github.com/repos/kzvdar42/joydance/tags"):
            print(
                "Error: Unable to fetch the latest release information. Please check the repository URL or your internet connection."
            )


async def update_check_context(_app: web.Application):
    task = asyncio.create_task(check_for_updates())
    task.add_done_callback(handle_task_exception)
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def on_cleanup(app: web.Application):
    await app[app_keys.JDNOW_ASSETS].close()


async def html_handler(request: web.Request):
    config_handler = request.app[app_keys.CONFIG_HANDLER]
    values = {
        "CONFIG": config_handler.data,
        "CONNECTIONS": config_handler.connections,
        "PAIRING_RULES": PAIRING_RULES,
        "VERSION": f"v{JOYDANCE_VERSION}",
    }
    with open(get_static_path("static/index.html"), encoding="utf-8") as f:
        html = re.sub(
            r"\[\[(CONFIG|CONNECTIONS|PAIRING_RULES|VERSION)\]\]",
            lambda match: json.dumps(values[match[1]]).replace("<", "\\u003c"),
            f.read(),
        )
    return web.Response(text=html, content_type="text/html")


async def discovery_handler(request: web.Request):
    try:
        consoles = await discover_consoles(request.app[app_keys.CONFIG_HANDLER].data["host_ip_addr"])
        return web.json_response({"consoles": consoles})
    except OSError:
        logger.debug("Local console discovery unavailable", exc_info=True)
        return web.json_response(
            {
                "error": "Could not scan the network. Close other controller apps using port 7000 and try again.",
            },
            status=503,
        )


async def connections_handler(request: web.Request):
    config = request.app[app_keys.CONFIG_HANDLER]
    try:
        if request.method == "POST":
            if request.content_type != "application/json":
                raise ValueError("Expected connection settings as JSON.")
            connection = config.save_connection(await request.json())
        elif request.method == "DELETE":
            config.delete_connection(request.match_info["id"])
        else:
            return web.json_response({"connections": config.connections})
        await ws_broadcast_response(request.app, WsCommand.GET_CONNECTIONS, config.connections)
        response = {"connections": config.connections}
        if request.method == "POST":
            response["connection"] = connection
        return web.json_response(response)
    except (ValueError, TypeError) as error:
        return web.json_response({"error": str(error)}, status=400)
    except KeyError as error:
        return web.json_response({"error": error.args[0]}, status=404)
    except OSError as error:
        return web.json_response({"error": str(error)}, status=503)


async def ws_send_response(ws, cmd, data):
    resp = {
        "cmd": "resp_" + cmd,
        "data": data,
    }
    # Ensure ws is not closed before sending
    if not ws.closed:
        await ws.send_json(resp)
    else:
        logger.warning("Attempted to send to a closed websocket. CMD: %s", cmd)


async def ws_broadcast_response(app: web.Application, cmd, data):
    async def send(ws):
        try:
            await ws_send_response(ws, cmd, data)
        except Exception:
            logger.exception("Error sending browser update: %s", cmd)

    browsers = [ws for ws in app[app_keys.WEBSOCKETS] if not ws.closed]
    if len(browsers) == 1:
        await send(browsers[0])
    elif browsers:
        await asyncio.gather(*(send(ws) for ws in browsers))


async def toggle_rumble(app: web.Application, ws, data):
    try:
        if not isinstance(data, dict) or type(data.get("enabled")) is not bool:
            raise ValueError("Invalid rumble setting.")
        serial = data.get("controller_serial")
        enabled = data["enabled"]
        logger.debug("toggle_rumble: serial=%s, enabled=%s", serial, enabled)

        if not isinstance(serial, str) or serial not in app[app_keys.CONTROLLERS]:
            logger.warning("Attempted to toggle rumble for unknown controller: %s", private_log_value(serial))
            return

        target = app[app_keys.GAME_CONNECTIONS].get(serial, app[app_keys.CONTROLLERS][serial])
        target.set_rumble(enabled)
        # Update the info for UI
        if serial in app[app_keys.CONTROLLERS_INFO]:
            app[app_keys.CONTROLLERS_INFO][serial]["rumble_enabled"] = enabled
            # Send update to client
            await ws_broadcast_response(app, WsCommand.UPDATE_CONTROLLER_STATE, app[app_keys.CONTROLLERS_INFO][serial])
        logger.debug("%s: toggle_rumble - completed successfully", serial)
    except Exception as e:
        logger.error("Error in toggle_rumble: %s", e, exc_info=True)
        raise


async def save_controller_settings(app: web.Application, data):
    if not isinstance(data, dict):
        raise ValueError("Invalid controller settings.")
    serial = data.get("controller_serial")
    if not isinstance(serial, str) or serial not in app[app_keys.CONTROLLERS]:
        raise ValueError("Unknown controller.")
    async with app[app_keys.CONNECTION_LOCKS][serial]:
        controller = app[app_keys.CONTROLLERS].get(serial)
        if controller is None:
            raise ValueError("Unknown controller.")
        settings = data.get("settings")
        app[app_keys.CONFIG_HANDLER].save_controller_settings(serial, settings)
        await controller.apply_motion_settings(**settings)
        game = app[app_keys.GAME_CONNECTIONS].get(serial)
        state = await game.get_state() if game is not None else await controller.get_state()
        app[app_keys.CONTROLLERS_INFO][serial].update(state)
        await ws_broadcast_response(app, WsCommand.UPDATE_CONTROLLER_STATE, app[app_keys.CONTROLLERS_INFO][serial])


async def websocket_handler(request: web.Request):
    ws = web.WebSocketResponse()
    try:
        await ws.prepare(request)
        request.app[app_keys.WEBSOCKETS].add(ws)
        async for msg in ws:
            if msg.type == WSMsgType.TEXT:
                cmd = None
                try:
                    msg_data = msg.json()
                    cmd = WsCommand(msg_data["cmd"])
                    data = msg_data.get("data", {})
                    logger.debug("got ws command %s", cmd)
                except (ValueError, KeyError) as e:
                    logger.error("Invalid message format: %s", e)
                    continue
                except Exception as e:
                    logger.error("Unexpected error parsing message: %s", e, exc_info=True)
                    continue

                try:
                    if cmd == WsCommand.GET_CONNECTIONS:
                        await ws_send_response(ws, cmd, request.app[app_keys.CONFIG_HANDLER].connections)
                    elif cmd in {WsCommand.SEARCH_INPUT, WsCommand.SELECT_SONG, WsCommand.RENAME_PLAYER}:
                        serial = data.get("controller_serial")
                        if not isinstance(serial, str) or serial not in request.app[app_keys.GAME_CONNECTIONS]:
                            logger.warning("%s received for unknown controller: %s", cmd, private_log_value(serial))
                            continue
                        joydance = request.app[app_keys.GAME_CONNECTIONS][serial]
                        if isinstance(joydance, JustDanceGameNow):
                            await jdnow_web.handle_action(joydance, ws, cmd, data, send_response=ws_send_response)
                        elif cmd == WsCommand.SEARCH_INPUT and joydance.is_connected and joydance.is_search_opened:
                            await joydance.send_message(
                                "JD_SubmitKeyboard_PhoneCommandData", {"keyboardOutput": data.get("text", "")}
                            )
                    elif cmd == WsCommand.GET_CONTROLLER_LIST:
                        controllers_info = await update_controllers_info(request.app)
                        await ws_send_response(ws, cmd, controllers_info)
                    elif cmd == WsCommand.CONNECT_CONTROLLER:
                        await connect_controller(request.app, ws, data)
                        await ws_send_response(ws, cmd, {})
                    elif cmd == WsCommand.DISCONNECT_CONTROLLER:
                        await disconnect_controller(request.app, ws, data)
                        await ws_send_response(ws, cmd, {})
                    elif cmd == WsCommand.REMOVE_CONTROLLER:
                        await remove_controller(
                            request.app, data.get("controller_serial") if isinstance(data, dict) else None
                        )
                    elif cmd == WsCommand.TOGGLE_RUMBLE:
                        await toggle_rumble(request.app, ws, data)
                    elif cmd == WsCommand.SAVE_CONTROLLER_SETTINGS:
                        result = {"controller_serial": data.get("controller_serial")} if isinstance(data, dict) else {}
                        try:
                            await save_controller_settings(request.app, data)
                        except (ValueError, OSError) as error:
                            result["error"] = str(error)
                        await ws_send_response(ws, cmd, result)
                    else:
                        logger.warning("Unknown command: %s", cmd)
                except Exception as e:
                    logger.error("Error handling command %s: %s", cmd, e, exc_info=True)
                    # Send error response to client
                    try:
                        error_response = {"error": str(e), "status": "error"}
                        if cmd == WsCommand.SAVE_CONTROLLER_SETTINGS and isinstance(data, dict):
                            error_response["controller_serial"] = data.get("controller_serial")
                        await ws_send_response(ws, cmd, error_response)
                    except Exception as send_error:
                        logger.error("Failed to send error response: %s", send_error, exc_info=True)
            elif msg.type == WSMsgType.ERROR:
                logger.error("ws connection closed with exception %s", ws.exception())
    except Exception as e:
        logger.error("Fatal error in websocket_handler: %s", e, exc_info=True)
    finally:
        request.app[app_keys.WEBSOCKETS].discard(ws)
        logger.debug("Websocket handler exiting")

    return ws


async def favicon_handler(request):
    return web.FileResponse(get_static_path("static/favicon.png"))


def get_static_path(relative_path):
    if getattr(sys, "frozen", False):
        # If the application is frozen (running as an executable)
        base_path = sys._MEIPASS  # This is where PyInstaller unpacks the files
    else:
        # If the application is running in a normal Python environment
        base_path = os.path.dirname(__file__)

    return os.path.join(base_path, relative_path)


def get_args():
    parser = argparse.ArgumentParser(prog="JoyDance")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    parser.add_argument("--safe-debug", action="store_true", help="Enable debug logging with private details redacted")
    parser.add_argument("--logs_filepath", default=None, help="Path to save logs to")
    parser.add_argument("--jdnow-sign-in-window", action="store_true", help=argparse.SUPPRESS)

    return parser.parse_args()


def asyncio_exception_handler(loop, context):
    """Global exception handler for asyncio tasks."""
    exception = context.get("exception")
    if exception:
        logger.error(
            "Uncaught exception in asyncio task: %s",
            exception,
            exc_info=(type(exception), exception, exception.__traceback__),
        )
    else:
        logger.error("Uncaught exception in asyncio: %s", context.get("message", "Unknown error"))
        logger.error("Full context: %s", context)


if __name__ == "__main__":
    args = get_args()
    if args.jdnow_sign_in_window:
        sys.exit(run_sign_in_window())

    configure_logging(debug=args.debug, safe_debug=args.safe_debug, log_path=args.logs_filepath)

    logger.info("Starting JoyDance application...")

    scoring_workers = JDNowScoringWorkers()
    try:
        app = web.Application()
        # Need to manually set media type mapping for js, as windows has a
        # bug in which it sometimes parses .js files at "text/plain"
        mimetypes.init()
        mimetypes.types_map[".js"] = "application/javascript"

        # Define app variables and load&save config
        app[app_keys.GAME_CONNECTIONS] = {}
        app[app_keys.WEBSOCKETS] = set()
        app[app_keys.CONNECTION_LOCKS] = defaultdict(asyncio.Lock)
        app[app_keys.JDNOW_GUEST_LOCK] = asyncio.Lock()
        app[app_keys.JDNOW_SIGN_IN_LOCK] = asyncio.Lock()
        app[app_keys.JDNOW_SCORING_WORKERS] = scoring_workers
        app[app_keys.JDNOW_ASSETS] = JDNowAssets()
        app[app_keys.CONTROLLERS] = {}
        app[app_keys.CONTROLLERS_INFO] = defaultdict(dict)
        config_handler = ConfigHandler(CONFIG_PATHS)
        app[app_keys.CONFIG_HANDLER] = config_handler
        app[app_keys.LOADED_CONFIG_PATH] = config_handler.current_cfg_path
        config_handler.save_data()
        app[app_keys.SAVED_CONFIG_PATH] = config_handler.current_cfg_path

        app.on_startup.append(on_startup)
        app.on_cleanup.append(on_cleanup)
        app.cleanup_ctx.append(controller_connection_monitor)
        app.cleanup_ctx.append(update_check_context)
        app.add_routes(
            [
                web.get("/", html_handler),
                web.get("/favicon.png", favicon_handler),
                web.get("/ws", websocket_handler),
                web.get("/discovery", discovery_handler),
                web.get("/connections", connections_handler),
                web.post("/connections", connections_handler),
                web.post(
                    "/jdnow/sign-in",
                    partial(
                        jdnow_web.sign_in_handler,
                        port=WEB_PORT,
                        app_path=os.path.abspath(__file__),
                        broadcast=ws_broadcast_response,
                    ),
                ),
                web.delete("/connections/{id}", connections_handler),
                web.static("/css", get_static_path("static/css")),
                web.static("/js", get_static_path("static/js")),
            ]
        )

        loop = asyncio.new_event_loop()
        loop.set_exception_handler(asyncio_exception_handler)
        web.run_app(
            app,
            host="0.0.0.0",
            port=WEB_PORT,
            loop=loop,
            print=lambda *args: print("======== Running on http://localhost:32623 ========"),
        )
    except KeyboardInterrupt:
        logger.info("Application stopped by user (KeyboardInterrupt)")
    except Exception as e:
        logger.critical("Critical error in main: %s", e, exc_info=True)
        if args.safe_debug:
            raise SystemExit(1) from None
        raise
    finally:
        scoring_workers.close()
