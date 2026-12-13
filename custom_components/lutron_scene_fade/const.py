"""Constants for Lutron Scene Fade."""

DOMAIN = "lutron_scene_fade"
LUTRON_DOMAIN = "lutron"

CONF_LUTRON_ENTRY_ID = "lutron_entry_id"

ATTR_SCENE = "scene"
ATTR_DURATION = "duration"
ATTR_CURVE = "curve"
ATTR_MIN_STEP = "min_step"
ATTR_MIN_INTERVAL = "min_interval"
ATTR_MAX_INTERVAL = "max_interval"
ATTR_INCLUDE_TRIM = "include_trim"

DEFAULT_CURVE = "linear"
DEFAULT_MIN_STEP = 1.0  # percent of full scale per step, at most
DEFAULT_MIN_INTERVAL = 15.0  # seconds between commands to one light, at least
DEFAULT_MAX_INTERVAL = 120.0  # longest single glide we ask a dimmer to do

COMMAND_SPACING = 0.2  # seconds between any two commands to the repeater
OVERRIDE_TOLERANCE = 3  # brightness units (of 255) before we call it a manual change

FETCH_TIMEOUT = 90
LOAD_RETRY_DELAYS = (30, 120, 600)

EVENT_FINISHED = f"{DOMAIN}_finished"
EVENT_RELEASED = f"{DOMAIN}_released"

SERVICE_FADE_TO_SCENE = "fade_to_scene"
SERVICE_STOP = "stop"
SERVICE_GET_SCENE = "get_scene"
SERVICE_RELOAD = "reload"
