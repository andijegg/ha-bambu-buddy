"""A look at the plate: the camera picture goes to an AI task, the answer comes back as a PlateView."""

from __future__ import annotations

import io
import logging
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util import dt as dt_util

from .api.plate import PLATE_STATES, PLATE_TYPES, PlateView
from .const import DOMAIN
from .plate_examples import MIME, Example, media_id

_LOGGER = logging.getLogger(__name__)

AI_TASK = "ai_task"
TASK_NAME = "Bambu Buddy plate check"

INSTRUCTIONS = """The picture is from the camera inside a 3D printer (Bambu Lab). Look at the print bed.

plate: "empty" if nothing lies on the bed: no printed part, no purge line, no skirt or brim, no support remains, \
no loose filament, no tool. "occupied" if anything lies or stands on the bed. "unclear" if the bed cannot be judged: \
picture too dark, bed out of view, tool head or a hand in the way.
plate_type: what is mounted as the bed.
- "build_plate": a normal print plate. Textured PEI is gold and grainy; smooth PEI and the engineering plate are \
dark grey to black; the cool plate is light grey; effect sheets are dark and sparkle. Plates have a handle tab at \
the rear and a white label strip at the front edge.
- "laser_platform": a matte black metal tray over the whole bed, its floor embossed with large hexagon outlines, \
thin black slats with sawtooth tips across it, comb-like notched rims left and right, white hazard stripes at the \
front corners. A black perforated grid panel may lie on the slats.
- "cutting_mat": a black mat on a black steel base, printed with a white grid of small crosses and checkerboard \
marks, a white-striped label at the rear ("LIGHT-GRIP" or "STRONG-GRIP"). A clear film on it may glare.
- "rotary": the rotary attachment stands on the laser platform: a black bar with white lettering and small checker \
marks, a motor block with a three-claw chuck at the left, a mug or can lying in it.
- "none": no plate mounted, the bare heat bed shows: black and smooth, small black-and-white checker squares near \
the corners, white lettering at the rear and front centre.
- "unclear": it cannot be told.
Material for the laser or the blade (a sheet of wood, acrylic, paper, leather) and a workpiece in the rotary \
attachment count as "occupied".
confidence: 0 to 100, how sure you are of "plate".
note: one short sentence on what you see on the bed.

The printer's own parts are not on the bed: tool head, nozzle, rods, belts, cables, the wiper and the purge chute \
at the back, the bed's handle and tabs, reflections, wipe marks, and the pattern, lettering and marks of the \
plate itself. Be strict: when in doubt between "empty" and "occupied", answer "occupied"."""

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


def with_examples(instructions: str, examples: list[Example]) -> str:
    """Tells the model which of the pictures it gets are only there to learn from."""
    if not examples:
        return instructions
    lines = [f"Picture {number}: {example.says}." for number, example in enumerate(examples, 1)]
    return (
        f"{instructions}\n\nYou get {len(examples) + 1} pictures. The first {len(examples)} are reference pictures the "
        "owner saved, to learn from; do not judge them:\n"
        + "\n".join(lines)
        + f"\nPicture {len(examples) + 1}, the last one, is the present picture: judge only this one. Compare it with "
        "the references: what differs from the empty reference of this same printer is what lies on the bed. Light, "
        "the position of the tool head and of the bed may differ from the references."
    )


async def async_ask(
    hass: HomeAssistant,
    ai_entity: str,
    camera_entity: str,
    hint: str | None,
    examples: list[Example] | None = None,
) -> PlateView | None:
    """Asks the model about the camera's present picture. None when it gave no usable answer."""
    examples = examples or []
    root = Path(hass.config.path())
    instructions = with_examples(INSTRUCTIONS, examples)
    if hint:
        instructions = f"{instructions}\n\nFrom the owner of this printer: {hint}"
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
                    *(
                        {
                            "media_content_id": media_id(DOMAIN, root, example),
                            "media_content_type": MIME[example.path.suffix.lower()],
                        }
                        for example in examples
                    ),
                    {"media_content_id": f"media-source://camera/{camera_entity}", "media_content_type": "image/jpeg"},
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
