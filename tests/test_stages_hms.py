"""Stage names and message texts."""

from __future__ import annotations

from custom_components.bambu_buddy.api.stages import STAGE_KEYS, STAGES, stage_key
from custom_components.bambu_buddy.hms import HmsTexts, normalize


def test_stage_keys() -> None:
    assert stage_key(16, True) == "paused_user"
    assert stage_key(5, True) == "m400_pause"
    assert stage_key(6, True) == "paused_filament_runout"
    assert stage_key(0, True) == "printing"
    assert stage_key(0, False) == "idle"
    assert stage_key(-1, True) == "idle" and stage_key(255, True) == "idle"
    assert stage_key(None, True) == "idle"
    assert stage_key(4711, True) == "unknown"
    # Every name the table uses can be a state of the sensor.
    assert set(STAGES.values()) <= set(STAGE_KEYS) and "unknown" in STAGE_KEYS


def test_codes_are_read_in_every_spelling() -> None:
    assert normalize("0500_0400_0002_0041") == "0500040000020041"
    assert normalize("HMS_0500_0400_0002_0041") == "0500040000020041"
    assert normalize("0500040000020041") == "0500040000020041"
    assert normalize("0300_400C") == "0300400C"
    assert normalize(None) == "" and normalize("") == ""


def test_texts() -> None:
    texts = HmsTexts()
    # Not loaded yet: nothing, and no error.
    assert texts.text("0500040000020041", "de") is None
    texts.load()
    assert texts.text("0500_0400_0002_0041", "de").startswith("Das Lasermodul")
    assert texts.text("0500040000020041", "en").startswith("The laser module")
    # A language without a table, and a regional variant, fall back sensibly.
    assert texts.text("0500040000020041", "fr").startswith("The laser module")
    assert texts.text("0500040000020041", "de-AT").startswith("Das Lasermodul")
    # A print error has eight digits.
    assert texts.text("0300_4000", "de").startswith("Das Homing der Z-Achse")
    assert texts.text("FFFF000000000001", "de") is None
    assert texts.text(None, "de") is None
