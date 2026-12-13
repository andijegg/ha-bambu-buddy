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


def test_with_a_room_sensor_a_look_waits_for_a_visit() -> None:
    from datetime import UTC, datetime, timedelta

    from custom_components.bambu_buddy.api.plate import PlateLooks, PlateView

    start = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)
    looks = PlateLooks(timedelta(minutes=5), by_presence=True)
    at = lambda seconds: start + timedelta(seconds=seconds)  # noqa: E731
    empty = PlateView("empty", "build_plate", 90, "", start)
    # The print ends: nobody came yet, and who left before the end does not count.
    assert not looks.due(True, at(0), False, at(-600))
    assert not looks.due(True, at(900), False, at(-600))
    # Somebody is there: not while they are. They leave: not at once, then one look.
    assert not looks.due(True, at(1000), True, at(-600))
    assert not looks.due(True, at(1070), False, at(1060))
    assert looks.due(True, at(1110), False, at(1060))
    assert not looks.due(True, at(1115), False, at(1060))
    # Found empty: a second look soon confirms it, then the plate is clear.
    assert not looks.result(empty)
    assert looks.due(True, at(1140), False, at(1060))
    assert looks.result(empty)
    # Found occupied: nothing more until the next visit.
    assert not looks.due(True, at(5000), False, at(1060))
    assert looks.due(True, at(6100), False, at(6000))
    assert not looks.result(PlateView("occupied", "build_plate", 95, "", start))
    assert not looks.due(True, at(9000), False, at(6000))
    # A new print: the count starts over.
    assert not looks.due(False, at(9100), False, at(6000))
    assert not looks.due(True, at(9200), False, at(6000))


def test_the_camera_decides_and_the_presence_sensor_only_stands_in() -> None:
    from datetime import UTC, datetime, timedelta

    from custom_components.bambu_buddy.api.plate import PlateLooks

    start = datetime(2026, 12, 13, 20, 13, tzinfo=UTC)
    at = lambda seconds: start + timedelta(seconds=seconds)  # noqa: E731
    looks = PlateLooks(timedelta(minutes=5), by_presence=True)
    assert not looks.due(True, at(0), False, at(-900), False, at(-900))
    # Somebody comes: camera and presence sensor both on.
    assert not looks.due(True, at(30), True, at(-900), True, at(-900))
    # The camera sees them leave; the presence sensor holds on for minutes. The look does not wait for it.
    assert not looks.due(True, at(110), False, at(100), True, at(-900))
    assert looks.due(True, at(150), False, at(100), True, at(-900))
    # A visit the camera missed: now the presence sensor decides, and waits until it is off.
    looks = PlateLooks(timedelta(minutes=5), by_presence=True)
    assert not looks.due(True, at(0), False, at(-900), False, at(-900))
    assert not looks.due(True, at(60), False, at(-900), True, at(-900))
    assert looks.due(True, at(400), False, at(-900), False, at(300))
