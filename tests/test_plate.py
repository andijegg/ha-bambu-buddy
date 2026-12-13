"""The plate sensor's word: when it counts."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from custom_components.bambu_buddy.api.plate import PlateLooks, PlateView, PlateWatch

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


def view(plate: str, confidence: int = 95) -> PlateView:
    return PlateView.from_answer({"plate": plate, "plate_type": "build_plate", "confidence": confidence}, T0)


def test_answer_is_read_strictly() -> None:
    seen = PlateView.from_answer({"plate": " Empty ", "plate_type": "Cutting_Mat", "confidence": "87.6", "note": 5}, T0)
    assert (seen.plate, seen.plate_type, seen.confidence, seen.note) == ("empty", "cutting_mat", 87, "5")
    made_up = PlateView.from_answer({"plate": "clean", "plate_type": "glass", "confidence": "sure"}, T0)
    assert (made_up.plate, made_up.plate_type, made_up.confidence, made_up.note) == ("unclear", "unclear", 0, "")
    assert PlateView.from_answer({"plate": "empty", "confidence": 400}, T0).confidence == 100


def test_looks_are_due_at_the_end_and_then_at_the_interval() -> None:
    looks = PlateLooks(timedelta(minutes=5))
    assert looks.due(False, minutes(0)) is False
    assert looks.due(True, minutes(1)) is True
    assert looks.due(True, minutes(2)) is False
    assert looks.due(True, minutes(5.9)) is False
    assert looks.due(True, minutes(6)) is True
    # The next print, and its end: at once again.
    assert looks.due(False, minutes(7)) is False
    assert looks.due(True, minutes(8)) is True


def test_two_empty_looks_in_a_row_clear() -> None:
    looks = PlateLooks(timedelta(minutes=5))
    assert looks.result(view("occupied")) is False
    assert looks.result(view("empty")) is False
    assert looks.result(view("empty")) is True
    # Said once.
    assert looks.result(view("empty")) is False


def test_doubt_starts_the_count_again() -> None:
    looks = PlateLooks(timedelta(minutes=5))
    assert looks.result(view("empty")) is False
    assert looks.result(view("empty", confidence=60)) is False
    assert looks.result(view("empty")) is False
    assert looks.result(None) is False
    assert looks.result(view("empty")) is False
    assert looks.result(view("unclear")) is False
    assert looks.result(view("empty")) is False
    assert looks.result(view("empty")) is True


def test_a_new_rest_starts_the_count_again() -> None:
    looks = PlateLooks(timedelta(minutes=5))
    looks.due(True, minutes(0))
    assert looks.result(view("empty")) is False
    looks.due(False, minutes(1))
    looks.due(True, minutes(2))
    assert looks.result(view("empty")) is False
