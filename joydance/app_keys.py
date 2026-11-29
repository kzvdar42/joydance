"""Typed keys for state shared by JoyDance's web handlers."""

from asyncio import Lock
from typing import Any

from aiohttp import web

from joydance.config_handler import ConfigHandler
from joydance.controllers import JoyConWrapper
from joydance.games.jdnow.assets import JDNowAssets
from joydance.games.jdnow.workers import JDNowScoringWorkers
from joydance.games.justdance_abstract import JustDanceGameAbstract


GAME_CONNECTIONS = web.AppKey[dict[str, JustDanceGameAbstract]]("game_connections")
WEBSOCKETS = web.AppKey[set[web.WebSocketResponse]]("websockets")
CONNECTION_LOCKS = web.AppKey[dict[str, Lock]]("connection_locks")
JDNOW_GUEST_LOCK = web.AppKey("jdnow_guest_lock", Lock)
JDNOW_SIGN_IN_LOCK = web.AppKey("jdnow_sign_in_lock", Lock)
JDNOW_SCORING_WORKERS = web.AppKey("jdnow_scoring_workers", JDNowScoringWorkers)
JDNOW_ASSETS = web.AppKey("jdnow_assets", JDNowAssets)
CONTROLLERS = web.AppKey[dict[str, JoyConWrapper]]("controllers")
CONTROLLERS_INFO = web.AppKey[dict[str, dict[str, Any]]]("controllers_info")
CONFIG_HANDLER = web.AppKey("config_handler", ConfigHandler)
LOADED_CONFIG_PATH = web.AppKey[str | None]("loaded_config_path")
SAVED_CONFIG_PATH = web.AppKey[str | None]("saved_config_path")
