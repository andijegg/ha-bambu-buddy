"""The plate sensor's word: when it counts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.bambu_buddy.api.plate import PlateWatch

T0 = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)
HOLD = timedelta(minutes=2)


def minutes(count: float) -> datetime:
    return T0 + timedelta(minutes=count)


def test_print_seen_then_empty_for_the_hold() -> None:
    watch = PlateWatch("empty", HOLD)
    assert watch.update(True, "occupied", minutes(0)) is False
    assert watch.update(True, "empty", minutes(1)) is False
    assert watch.update(True, "empty", minutes(2)) is False
    assert watch.update(True, "Empty", minutes(3)) is True
    # Said once.
    assert watch.update(True, "empty", minutes(4)) is False


def test_empty_from_the_start_is_not_trusted() -> None:
    watch = PlateWatch("empty", HOLD)
    for minute in range(10):
        assert watch.update(True, "empty", minutes(minute)) is False


def test_a_hand_in_the_picture_starts_the_hold_again() -> None:
    watch = PlateWatch("empty", HOLD)
    watch.update(True, "occupied", minutes(0))
    watch.update(True, "empty", minutes(1))
    assert watch.update(True, "occupied", minutes(2)) is False
    assert watch.update(True, "empty", minutes(3)) is False
    assert watch.update(True, "empty", minutes(4)) is False
    assert watch.update(True, "empty", minutes(5)) is True


def test_no_word_is_no_evidence() -> None:
    watch = PlateWatch("empty", HOLD)
    watch.update(True, "occupied", minutes(0))
    watch.update(True, "empty", minutes(1))
    assert watch.update(True, "unavailable", minutes(4)) is False
    assert watch.update(True, None, minutes(5)) is False
    assert watch.update(True, "empty", minutes(6)) is False
    assert watch.update(True, "empty", minutes(8)) is True


def test_not_waiting_forgets() -> None:
    watch = PlateWatch("empty", HOLD)
    watch.update(True, "occupied", minutes(0))
    # The next print runs; what was seen before does not count for its end.
    assert watch.update(False, "occupied", minutes(1)) is False
    assert watch.update(True, "empty", minutes(60)) is False
    assert watch.update(True, "empty", minutes(70)) is False


def test_binary_sensor_off_means_empty() -> None:
    watch = PlateWatch("off", HOLD)
    watch.update(True, "on", minutes(0))
    watch.update(True, "off", minutes(1))
    assert watch.update(True, "off", minutes(3)) is True
