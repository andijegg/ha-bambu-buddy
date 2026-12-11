"""The printers' HMS and error codes in words, in German or English.

Bambuddy describes a message in English only. The tables in `hms/` come from ha-bambulab (see hms/LICENSE.txt).
"""

from __future__ import annotations

import gzip
import json
import logging
from pathlib import Path
from typing import Any

_LOGGER = logging.getLogger(__name__)
_FOLDER = Path(__file__).parent / "hms"
LANGUAGES = ("de", "en")


def normalize(code: str | None) -> str:
    """ "0700_8010", "HMS_0500_0400_0002_0041", "0x8010" -> the bare hex digits, upper case."""
    if not code:
        return ""
    text = str(code).upper().removeprefix("HMS_").removeprefix("0X")
    return "".join(ch for ch in text if ch in "0123456789ABCDEF")


def _load(language: str) -> dict[str, dict[str, Any]]:
    try:
        with gzip.open(_FOLDER / f"hms_{language}.json.gz", "rt", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as err:
        _LOGGER.warning("HMS texts for %s not readable: %s", language, type(err).__name__)
        return {}
    return data if isinstance(data, dict) else {}


class HmsTexts:
    """Reads the tables once; `load` blocks and belongs in an executor."""

    def __init__(self) -> None:
        self._tables: dict[str, dict[str, dict[str, Any]]] = {}

    def load(self) -> None:
        self._tables = {language: _load(language) for language in LANGUAGES}

    def text(self, code: str | None, language: str | None, model: str | None = None) -> str | None:
        """The message for a code, in the language asked for, else in English; None when the code is unknown."""
        bare = normalize(code)
        if not bare:
            return None
        # 16 digits: an HMS message. 8: a print error.
        kind = "device_hms" if len(bare) > 8 else "device_error"
        wanted = (language or "en").split("-")[0].lower()
        for lang in dict.fromkeys((wanted, "en")):
            entry = self._tables.get(lang, {}).get(kind, {}).get(bare)
            if not isinstance(entry, dict) or not entry:
                continue
            # Several wordings: the one for this model, else the one for all models, else the first.
            general = None
            for wording, models in entry.items():
                if model and model in (models or []):
                    return wording
                if not models and general is None:
                    general = wording
            return general or next(iter(entry))
        return None
