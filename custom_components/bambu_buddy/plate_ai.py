"""A look at the plate: the camera picture goes to an AI task, the answer comes back as a PlateView."""

from __future__ import annotations

import io
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .api.plate import PLATE_STATES, PLATE_TYPES, PlateView

_LOGGER = logging.getLogger(__name__)

AI_TASK = "ai_task"
TASK_NAME = "Bambu Buddy plate check"

INSTRUCTIONS = """The picture is from the camera inside a 3D printer (Bambu Lab). Look at the print bed.

plate: "empty" if nothing lies on the bed: no printed part, no purge line, no skirt or brim, no support remains, \
no loose filament, no tool. "occupied" if anything lies or stands on the bed. "unclear" if the bed cannot be judged: \
picture too dark, bed out of view, tool head or a hand in the way.
plate_type: what is mounted as the bed. "build_plate" for a normal print plate (textured or smooth, often gold, \
black or grey), "laser_platform" for the laser platform (metal grid or slats), "cutting_mat" for the cutting mat \
(a mat with a printed grid, often green), "none" if no plate is mounted and the bare heat bed shows, "unclear" if \
it cannot be told.
confidence: 0 to 100, how sure you are of "plate".
note: one short sentence on what you see on the bed.

The printer's own parts are not on the bed: tool head, nozzle, rods, belts, cables, the wiper and the purge chute \
at the back, the bed's handle and tabs, reflections, and the pattern of the plate itself. Be strict: when in doubt \
between "empty" and "occupied", answer "occupied"."""

STRUCTURE: dict[str, Any] = {
    "plate": {
        "description": "Whether anything lies on the print bed",
        "required": True,
        "selector": {"select": {"options": list(PLATE_STATES)}},
    },
    "plate_type": {
        "description": "What is mounted as the bed",
        "required": True,
        "selector": {"select": {"options": list(PLATE_TYPES)}},
    },
    "confidence": {
        "description": "0 to 100, how sure of plate",
        "required": True,
        "selector": {"number": {"min": 0, "max": 100}},
    },
    "note": {"description": "One short sentence on what is on the bed", "selector": {"text": {}}},
}

# Mean difference of two signatures (0..255) below which the picture counts as unchanged.
SAME_PICTURE = 3.0


def signature(picture: bytes) -> bytes | None:
    """The picture, small and grey: enough to tell whether anything moved. None without Pillow or a picture."""
    try:
        from PIL import Image

        with Image.open(io.BytesIO(picture)) as image:
            return image.convert("L").resize((24, 16)).tobytes()
    except Exception:
        return None


def same_picture(one: bytes | None, other: bytes | None) -> bool:
    if one is None or other is None or len(one) != len(other) or not one:
        return False
    return sum(abs(a - b) for a, b in zip(one, other, strict=True)) / len(one) < SAME_PICTURE


async def async_ask(hass: HomeAssistant, ai_entity: str, camera_entity: str, hint: str | None) -> PlateView | None:
    """Asks the model about the camera's present picture. None when it gave no usable answer."""
    instructions = INSTRUCTIONS if not hint else f"{INSTRUCTIONS}\n\nFrom the owner of this printer: {hint}"
    try:
        response = await hass.services.async_call(
            AI_TASK,
            "generate_data",
            {
                "task_name": TASK_NAME,
                "entity_id": ai_entity,
                "instructions": instructions,
                "structure": STRUCTURE,
                "attachments": [
                    {"media_content_id": f"media-source://camera/{camera_entity}", "media_content_type": "image/jpeg"}
                ],
            },
            blocking=True,
            return_response=True,
        )
    except HomeAssistantError as err:
        _LOGGER.warning("No answer about the plate from %s: %s", ai_entity, err)
        return None
    except Exception:
        _LOGGER.exception("No answer about the plate from %s", ai_entity)
        return None
    answer = (response or {}).get("data")
    if not isinstance(answer, dict):
        _LOGGER.warning("%s answered without the fields asked for: %s", ai_entity, str(answer)[:200])
        return None
    return PlateView.from_answer(answer, dt_util.utcnow())
