from enum import Enum, StrEnum

JOYDANCE_VERSION = "1.0.0"
UBI_APP_ID = "210da0fb-d6a5-4ed1-9808-01e86f0de7fb"
UBI_SKU_ID = "jdcompanion-android"
# Melody Online Controller 1.1.0 uses this service for code and punch pairing.
JDMO_PAIRING_URL = "https://jmcs-main.c0llydoll.com/sessions"

# Controller app 7.1.0 uses a 15-second connection timer and supports protocols through 5.
JD_HANDSHAKE_TIMEOUT = 15
JD_MAX_PROTOCOL_VERSION = 5
JD_SERVICE_TIMEOUT = 15
JD_PING_INTERVAL = 5
JD_PING_TIMEOUT = 10


class PairingState(Enum):
    IDLE = 0
    GETTING_TOKEN = 1
    PAIRING = 2
    CONNECTING = 3
    CONNECTED = 4
    DISCONNECTING = 5
    DISCONNECTED = 10

    ERROR_CONTROLLER = 101
    ERROR_CONNECTION = 102
    ERROR_INVALID_PAIRING_CODE = 103
    ERROR_PUNCH_PAIRING = 104
    ERROR_HOLE_PUNCHING = 105
    ERROR_CONSOLE_CONNECTION = 106


class WsSubprotocolVersion(StrEnum):
    V1 = "v1"
    V2 = "v2"


WS_SUBPROTOCOLS = {
    WsSubprotocolVersion.V1: "v1.phonescoring.jd.ubisoft.com",
    WsSubprotocolVersion.V2: "v2.phonescoring.jd.ubisoft.com",
}


class WsCommand(StrEnum):
    GET_CONNECTIONS = "get_connections"
    GET_CONTROLLER_LIST = "get_controller_list"
    CONNECT_CONTROLLER = "connect_controller"
    DISCONNECT_CONTROLLER = "disconnect_controller"
    REMOVE_CONTROLLER = "remove_controller"
    UPDATE_CONTROLLER_STATE = "update_controller_state"
    SEARCH_INPUT = "search_input"
    SELECT_SONG = "select_song"
    RENAME_PLAYER = "rename_player"
    SHOW_SEARCH = "show_search"
    HIDE_SEARCH = "hide_search"
    TOGGLE_RUMBLE = "toggle_rumble"
    SAVE_CONTROLLER_SETTINGS = "save_controller_settings"


class PairingMethod(StrEnum):
    DEFAULT = "default"
    FAST = "fast"
    OLD = "old"
    JDMO = "jdmo"
    JD23 = "jd23"
    JDNOW = "jdnow"


class UiLayer(StrEnum):
    MAIN = "main"
    POPUP = "popup"


FRAME_DURATION = 0.015  # ~60fps
SEND_FREQ_MS = 0.05
ACCEL_ACQUISITION_FREQ_HZ = 200  # Hz
ACCEL_ACQUISITION_LATENCY = 0  # ms
ACCEL_MAX_RANGE = 8  # ±G


class Command(Enum):
    UP = 3690595578
    RIGHT = 1099935642
    DOWN = 2467711647
    LEFT = 3652315484
    ACCEPT = 1084313942

    V1_KEYBOARD_ERROR_OK = 185785632
    V1_FAVORITE = 2424896653

    PAUSE = "PAUSE"
    NEXT_ACTION = "NEXT_ACTION"
    VALIDATE = "SHORTCUT_VALIDATE"
    FTUE_FINISH = "PHONE_FTUE_FINISH"
    PLAY_UNLOCKED_MAP = "SHORTCUT_PLAY_UNLOCKED_MAP"

    BACK = "SHORTCUT_BACK"
    CHANGE_DANCERCARD = "SHORTCUT_CHANGE_DANCERCARD"
    DONT_SHOW_ANYMORE = "SHORTCUT_DONT_SHOW_ANYMORE"
    FAVORITE = "SHORTCUT_FAVORITE"
    GOTO_SONGSTAB = "SHORTCUT_GOTO_SONGSTAB"
    GOTO_PLAYLISTSTAB = "SHORTCUT_GOTO_PLAYLISTSTAB"
    JDNOW_TOGGLE_WORKOUT = "JDNOW_TOGGLE_WORKOUT"
    SKIP = "SHORTCUT_SKIP"
    IGNORE = "SHORTCUT_IGNORE"
    COMMUNITY_POLL_CHANGE_POOL = "SHORTCUT_COMMUNITY_POLL_CHANGE_POOL"
    SORTING = "SHORTCUT_SORTING"
    SWAP_GENDER = "SHORTCUT_SWAP_GENDER"
    SWEAT_ACTIVATION = "SHORTCUT_SWEAT_ACTIVATION"
    TOGGLE_COOP = "SHORTCUT_TOGGLE_COOP"
    TOGGLE_RUMBLE = "SHORTCUT_TOGGLE_RUMBLE"
    TOGGLE_AUTOSCROLLING = "SHORTCUT_TOGGLE_AUTOSCROLLING"
    TOGGLE_RELATED_SONGS_AUTOPLAY = "SHORTCUT_TOGGLE_RELATED_SONGS_AUTOPLAY"
    TOGGLE_SUBTITLES = "SHORTCUT_TOGGLE_SUBTITLES"
    TOGGLE_VIDEO_PLAYBACK = "SHORTCUT_TOGGLE_VIDEO_PLAYBACK"
    VIDEO_RESTART = "SHORTCUT_VIDEO_RESTART"
    UPLAY = "SHORTCUT_UPLAY"

    ACTIVATE_DANCERCARD = "SHORTCUT_ACTIVATE_DANCERCARD"
    ACTIVATE_DANCER_PROFILE = "SHORTCUT_DANCERPROFILE"
    DELETE_DANCERCARD = "SHORTCUT_DELETE_DANCERCARD"

    DELETE_PLAYLIST = "SHORTCUT_DELETE_PLAYLIST"
    SAVE_PLAYLIST = "SHORTCUT_SAVE_PLAYLIST"
    PLAYLIST_RENAME = "SHORTCUT_PLAYLIST_RENAME"
    PLAYLIST_DELETE_SONG = "SHORTCUT_PLAYLIST_DELETE_SONG"
    PLAYLIST_MOVE_SONG_LEFT = "SHORTCUT_PLAYLIST_MOVE_SONG_LEFT"
    PLAYLIST_MOVE_SONG_RIGHT = "SHORTCUT_PLAYLIST_MOVE_SONG_RIGHT"

    TIPS_NEXT = "SHORTCUT_TIPS_NEXT"
    TIPS_PREVIOUS = "SHORTCUT_TIPS_PREVIOUS"

    SHORTCUT_SEARCH = "SHORTCUT_SEARCH"
    SHORTCUT_EXTRA = "SHORTCUT_EXTRA"
    UPLOAD = "SHORTCUT_UPLOAD"
    JD23_QUICK_CHAT = "JD23_QUICK_CHAT"
    JD23_GROUP = "JD23_GROUP"
    JD23_FULLSCREEN = "JD23_FULLSCREEN"
    JD23_SWEAT = "JD23_SWEAT"
    JD23_DECADES = "JD23_DECADES"
    JD23_ACTIVITIES = "JD23_ACTIVITIES"


V2_INPUT_MAPPING_KEYS = {
    Command.UP: "UP",
    Command.RIGHT: "RIGHT",
    Command.DOWN: "DOWN",
    Command.LEFT: "LEFT",
    Command.ACCEPT: "VALID",
}


V2_TAKEOVER_HOLD_DURATION = 2.0


class JoyConButton(StrEnum):
    # Joy-Con (L)
    UP = "up"
    RIGHT = "right"
    DOWN = "down"
    LEFT = "left"
    L = "l"
    ZL = "zl"
    MINUS = "minus"
    CAPTURE = "capture"
    LEFT_STICK = "stick_l_btn"
    LEFT_SR = "left_sr"
    LEFT_SL = "left_sl"

    # Joy-Con (R)
    A = "a"
    B = "b"
    X = "x"
    Y = "y"
    R = "r"
    ZR = "zr"
    PLUS = "plus"
    HOME = "home"
    RIGHT_STICK = "stick_r_btn"
    RIGHT_SL = "right_sl"
    RIGHT_SR = "right_sr"
    CHARGING_GRIP = "charging-grip"


# Assign buttons on Joy-Con (R) with commands
BUTTON_MAPPING = {
    JoyConButton.A: [
        Command.VALIDATE,
        Command.FTUE_FINISH,
        Command.PLAY_UNLOCKED_MAP,
        Command.ACCEPT,
    ],
    JoyConButton.B: [Command.BACK],
    JoyConButton.X: [
        Command.JD23_QUICK_CHAT,
        Command.DELETE_DANCERCARD,
        Command.DELETE_PLAYLIST,
        Command.GOTO_SONGSTAB,
        Command.GOTO_PLAYLISTSTAB,
        Command.PLAYLIST_DELETE_SONG,
        Command.SKIP,
        Command.IGNORE,
        Command.COMMUNITY_POLL_CHANGE_POOL,
        Command.TOGGLE_SUBTITLES,
        Command.SORTING,
        Command.SWAP_GENDER,
        Command.TOGGLE_COOP,
        Command.V1_FAVORITE,
        Command.ACTIVATE_DANCER_PROFILE,
    ],
    JoyConButton.Y: [
        Command.JD23_GROUP,
        Command.SHORTCUT_EXTRA,
        # shortcut: no verified Switch binding for My Uploads; use Y until confirmed.
        Command.UPLOAD,
        Command.ACTIVATE_DANCERCARD,
        Command.CHANGE_DANCERCARD,
        Command.SWEAT_ACTIVATION,
        Command.UPLAY,
        Command.SHORTCUT_SEARCH,
        Command.JDNOW_TOGGLE_WORKOUT,
        Command.VIDEO_RESTART,
    ],
    JoyConButton.PLUS: [
        Command.JD23_SWEAT,
        Command.DONT_SHOW_ANYMORE,
        Command.FAVORITE,
        Command.PLAYLIST_RENAME,
        Command.SAVE_PLAYLIST,
        Command.TOGGLE_VIDEO_PLAYBACK,
        Command.PAUSE,
    ],
    JoyConButton.R: [
        Command.JD23_FULLSCREEN,
        Command.PLAYLIST_MOVE_SONG_LEFT,
        Command.TIPS_PREVIOUS,
        Command.TOGGLE_RUMBLE,
    ],
    JoyConButton.ZR: [
        Command.JD23_DECADES,
        Command.PLAYLIST_MOVE_SONG_RIGHT,
        Command.TIPS_NEXT,
        Command.TOGGLE_RELATED_SONGS_AUTOPLAY,
        Command.NEXT_ACTION,
    ],
    JoyConButton.RIGHT_STICK: [Command.JD23_ACTIVITIES, Command.TOGGLE_AUTOSCROLLING],
}

# Same with Joy-Con (L)
BUTTON_MAPPING[JoyConButton.UP] = BUTTON_MAPPING[JoyConButton.X]
BUTTON_MAPPING[JoyConButton.RIGHT] = BUTTON_MAPPING[JoyConButton.A]
BUTTON_MAPPING[JoyConButton.DOWN] = BUTTON_MAPPING[JoyConButton.B]
BUTTON_MAPPING[JoyConButton.LEFT] = BUTTON_MAPPING[JoyConButton.Y]
BUTTON_MAPPING[JoyConButton.MINUS] = BUTTON_MAPPING[JoyConButton.PLUS]
BUTTON_MAPPING[JoyConButton.L] = BUTTON_MAPPING[JoyConButton.R]
BUTTON_MAPPING[JoyConButton.ZL] = BUTTON_MAPPING[JoyConButton.ZR]
BUTTON_MAPPING[JoyConButton.LEFT_STICK] = BUTTON_MAPPING[JoyConButton.RIGHT_STICK]

PRO_BUTTON_MAPPING = {
    **BUTTON_MAPPING,
    JoyConButton.UP: [Command.UP],
    JoyConButton.RIGHT: [Command.RIGHT],
    JoyConButton.DOWN: [Command.DOWN],
    JoyConButton.LEFT: [Command.LEFT],
    JoyConButton.MINUS: [Command.BACK],
    JoyConButton.L: BUTTON_MAPPING[JoyConButton.R],
    JoyConButton.ZL: BUTTON_MAPPING[JoyConButton.R],
    JoyConButton.R: BUTTON_MAPPING[JoyConButton.ZR],
}


# Base controller state before connection
BASE_CONTROLLER_STATE_INFO = {
    "state": PairingState.IDLE.value,
    "pairing_code": "",
}
