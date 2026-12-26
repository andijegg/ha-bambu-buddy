"""Constants of the Bambu Buddy integration."""

from __future__ import annotations

from datetime import timedelta

DOMAIN = "bambu_buddy"

CONF_PRINTERS = "printers"
# Options
CONF_CAMERA = "camera"
CONF_QUEUE = "queue"
CONF_MAINTENANCE = "maintenance"
CONF_STATISTICS = "statistics"
CONF_AUTO_ACKNOWLEDGE = "auto_acknowledge_minutes"
# Address of the update helper next to Bambuddy; without one, a new release is only shown.
CONF_UPDATER_URL = "updater_url"

# A sensor per printer that sees the empty plate: {printer id as text: entity id}.
CONF_PLATE_SENSORS = "plate_sensors"
CONF_PLATE_EMPTY_STATE = "plate_empty_state"
CONF_PLATE_EMPTY_MINUTES = "plate_empty_minutes"

# A model that looks at the camera picture: an ai_task entity, how often, and what the owner wants it to know.
CONF_PLATE_AI = "plate_ai_task"
CONF_PLATE_AI_MINUTES = "plate_ai_minutes"
CONF_PLATE_PRESENCE = "plate_presence"
CONF_PLATE_PERSON = "plate_person"
CONF_PLATE_AI_HINT = "plate_ai_hint"

DEFAULT_AUTO_ACKNOWLEDGE = 10
DEFAULT_PLATE_AI_MINUTES = 5
DEFAULT_PLATE_EMPTY_STATE = "empty"
DEFAULT_PLATE_EMPTY_MINUTES = 2

# With the live connection up, the timer is only a net.
POLL_LIVE = timedelta(seconds=30)
POLL_ALONE = timedelta(seconds=10)
# While Bambuddy has not said how a job ended.
POLL_VERDICT = 5
# Maintenance, queue, statistics, updates.
POLL_SERVER = timedelta(minutes=5)
# The chamber light needs a moment before the camera picture is bright.
PLATE_LIGHT_SETTLE = 4
# After a command, the printer needs a moment before its status shows it.
COMMAND_SETTLE = 1.5

# An update of Bambuddy: how often to ask the helper, and when to stop asking.
UPDATER_POLL = 3
UPDATER_TIMEOUT = 30 * 60

LIVE_BACKOFF_FIRST = 5
LIVE_BACKOFF_MAX = 300

# Fired on the bus for every print event: {printer_id, serial, name, type, job}.
EVENT_BAMBU = "bambu_buddy_event"

# What the key's owner must hold.
PERMISSION_READ = "printers:read"
PERMISSION_CONTROL = "printers:control"
PERMISSION_CAMERA = "camera:view"
PERMISSION_CLOUD = "cloud:auth"
PERMISSION_CREATE_KEY = "api_keys:create"

# The key the guided setup creates.
KEY_NAME = "Home Assistant"
KEY_RIGHTS = {
    "can_read_status": True,
    "can_control_printer": True,
    "can_queue": True,
    "can_manage_maintenance": True,
    "can_manage_library": True,
    "can_access_cloud": True,
    "can_manage_inventory": False,
    "can_manage_archives": False,
    "can_manage_projects": False,
}

CARD_URL = "/bambu_buddy/bambu-buddy-card.js"
