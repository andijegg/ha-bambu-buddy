"""Idle, finished, cancelled and failed are told apart."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from custom_components.bambu_buddy.api import (
    JobResult,
    PrinterState,
    PrintEvent,
    PrintLogEntry,
    PrintStatus,
    PrintTracker,
    ResultSource,
    classify,
)

from .conftest import load, with_state

T0 = datetime(2026, 11, 23, 12, 0, 0, tzinfo=UTC)
HMS = [{"code": "0x8010", "full_code": "0700_8010", "severity": 2, "description": "AMS assist motor overloaded"}]


def minutes(count: float) -> timedelta:
    return timedelta(minutes=count)


def state(raw, gcode_state: str, **changes) -> PrinterState:
    return PrinterState.from_api(with_state(raw, gcode_state, **changes))


def log_entry(status: str, reason: str | None = None, ended: datetime = T0) -> PrintLogEntry:
    return PrintLogEntry.from_api(
        {
            "id": 99,
            "printer_id": 1,
            "print_name": "Abdeckplatte",
            "status": status,
            "failure_reason": reason,
            "started_at": (ended - minutes(30)).isoformat(),
            "completed_at": ended.isoformat(),
            "duration_seconds": 1800,
            "filament_used_grams": 12.0,
        }
    )


def running_tracker(raw) -> PrintTracker:
    """A tracker that has seen a job start and print."""
    tracker = PrintTracker()
    tracker.update(state(raw, "IDLE"), T0 - minutes(40))
    tracker.update(state(raw, "RUNNING", progress=50.0), T0 - minutes(30))
    return tracker


# --- the recorded printers, as found after a restart ----------------------


def test_recorded_h2c_is_cancelled_not_active(raw_h2c) -> None:
    """The case that started all this: FAILED, 0 %, and the tile said active."""
    newest = PrintLogEntry.from_api(load("print_log_h2c.json")["items"][0])
    tracker = PrintTracker()
    tracker.update(PrinterState.from_api(raw_h2c), newest.completed_at + minutes(1))
    tracker.apply_log_entry(newest)
    snapshot = tracker.update(PrinterState.from_api(raw_h2c), newest.completed_at + minutes(5))
    assert snapshot.status is PrintStatus.CANCELLED
    assert snapshot.active is False
    assert snapshot.gcode_state == "FAILED"
    assert snapshot.events == ()
    result = snapshot.last_result
    assert (result.result, result.source) == (JobResult.CANCELLED, ResultSource.REPORTED)
    assert result.reason == "userCancelled"
    assert result.name == "Abdeckplatte" and result.filament_grams == 15.3


def test_recorded_h2c_returns_to_idle_by_itself(raw_h2c) -> None:
    newest = PrintLogEntry.from_api(load("print_log_h2c.json")["items"][0])
    tracker = PrintTracker()
    tracker.update(PrinterState.from_api(raw_h2c), newest.completed_at + minutes(1))
    tracker.apply_log_entry(newest)
    early = tracker.update(PrinterState.from_api(raw_h2c), newest.completed_at + minutes(9))
    assert early.status is PrintStatus.CANCELLED
    late = tracker.update(PrinterState.from_api(raw_h2c), newest.completed_at + minutes(10))
    assert late.status is PrintStatus.IDLE
    # What happened stays readable.
    assert late.last_result.result is JobResult.CANCELLED and late.gcode_state == "FAILED"


def test_recorded_p1s_stays_finished_until_acknowledged(raw_p1s) -> None:
    newest = PrintLogEntry.from_api(load("print_log_p1s.json")["items"][0])
    tracker = PrintTracker()
    tracker.update(PrinterState.from_api(raw_p1s), T0)
    tracker.apply_log_entry(newest)
    assert tracker.update(PrinterState.from_api(raw_p1s), T0 + timedelta(days=3)).status is PrintStatus.FINISHED
    assert tracker.acknowledge() is True
    assert tracker.update(PrinterState.from_api(raw_p1s), T0 + timedelta(days=3)).status is PrintStatus.IDLE

    # Home Assistant restarts: the acknowledgement was stored.
    again = PrintTracker()
    again.restore(tracker.acknowledged_key)
    again.update(PrinterState.from_api(raw_p1s), T0 + timedelta(days=4))
    again.apply_log_entry(newest)
    assert again.update(PrinterState.from_api(raw_p1s), T0 + timedelta(days=4)).status is PrintStatus.IDLE


def test_plate_cleared_somewhere_else(raw_p1s) -> None:
    """Bambuddy drops `awaiting_plate_clear`: someone reported the plate clear in another app."""
    tracker = PrintTracker()
    assert tracker.update(PrinterState.from_api(raw_p1s), T0).status is PrintStatus.FINISHED
    cleared = state(raw_p1s, "FINISH", awaiting_plate_clear=False)
    assert tracker.update(cleared, T0 + minutes(5)).status is PrintStatus.IDLE
    assert tracker.acknowledged_key is not None
    # The next job starts clean and ends as finished again.
    tracker.update(state(raw_p1s, "RUNNING", awaiting_plate_clear=True), T0 + minutes(10))
    finished = tracker.update(state(raw_p1s, "FINISH", awaiting_plate_clear=True), T0 + minutes(60))
    assert finished.status is PrintStatus.FINISHED


def test_flag_never_set_is_no_acknowledgement(raw_p1s) -> None:
    """A finished print without the flag stays finished: only the change counts."""
    tracker = PrintTracker()
    unflagged = state(raw_p1s, "FINISH", awaiting_plate_clear=False)
    assert tracker.update(unflagged, T0).status is PrintStatus.FINISHED
    assert tracker.update(unflagged, T0 + minutes(5)).status is PrintStatus.FINISHED


def test_recorded_a1mini_is_idle(raw_a1mini) -> None:
    tracker = PrintTracker()
    snapshot = tracker.update(PrinterState.from_api(raw_a1mini), T0)
    assert snapshot.status is PrintStatus.IDLE and not snapshot.active
    assert tracker.acknowledge() is False


# --- a job, live ----------------------------------------------------------


def test_events_of_a_good_print(raw_h2c) -> None:
    tracker = PrintTracker()
    assert tracker.update(state(raw_h2c, "IDLE"), T0).events == ()
    start = tracker.update(state(raw_h2c, "PREPARE"), T0 + minutes(1))
    assert start.events == (PrintEvent.STARTED,) and start.status is PrintStatus.PREPARING and start.active
    printing = tracker.update(state(raw_h2c, "RUNNING"), T0 + minutes(3))
    assert printing.events == () and printing.status is PrintStatus.PRINTING
    paused = tracker.update(state(raw_h2c, "PAUSE"), T0 + minutes(5))
    assert paused.events == (PrintEvent.PAUSED,) and paused.status is PrintStatus.PAUSED and paused.active
    assert tracker.update(state(raw_h2c, "RUNNING"), T0 + minutes(6)).events == (PrintEvent.RESUMED,)
    done = tracker.update(state(raw_h2c, "FINISH", progress=100.0), T0 + minutes(40))
    assert done.events == (PrintEvent.FINISHED,) and done.status is PrintStatus.FINISHED and not done.active
    # Nothing fires twice.
    assert tracker.update(state(raw_h2c, "FINISH", progress=100.0), T0 + minutes(41)).events == ()


def test_stop_through_bambuddy(raw_h2c) -> None:
    """Stopped in Bambuddy, the app or Home Assistant: Bambuddy says cancelled."""
    tracker = running_tracker(raw_h2c)
    first = tracker.update(state(raw_h2c, "FAILED"), T0)
    # No event before Bambuddy has had its say, and no guessed state: it keeps its last value. Never "active".
    assert first.events == () and first.active is False and first.status is PrintStatus.PRINTING
    tracker.apply_print_complete({"status": "cancelled", "subtask_name": "Abdeckplatte"}, T0)
    snapshot = tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=1))
    assert snapshot.events == (PrintEvent.CANCELLED,)
    assert snapshot.status is PrintStatus.CANCELLED
    assert snapshot.last_result.source is ResultSource.REPORTED
    assert tracker.update(state(raw_h2c, "FAILED"), T0 + minutes(1)).events == ()


def test_stop_on_the_printer_screen(raw_h2c) -> None:
    """Bambuddy logs this as failed, without a reason: taken as cancelled."""
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED"), T0)
    tracker.apply_log_entry(log_entry("failed"))
    snapshot = tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=2))
    assert snapshot.events == (PrintEvent.CANCELLED,)
    assert snapshot.status is PrintStatus.CANCELLED
    assert snapshot.last_result.source is ResultSource.INFERRED


def test_real_failure_with_reason(raw_h2c) -> None:
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0)
    tracker.apply_log_entry(log_entry("failed", "filamentRunout"))
    snapshot = tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0 + timedelta(seconds=2))
    assert snapshot.events == (PrintEvent.FAILED,)
    assert snapshot.status is PrintStatus.FAILED
    assert snapshot.last_result.reason == "filamentRunout"
    # A failure waits for a person: no return to idle by itself.
    assert tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0 + timedelta(days=2)).status is PrintStatus.FAILED
    assert tracker.acknowledge()
    assert tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(days=2)).status is PrintStatus.IDLE


def test_real_failure_with_hms_only(raw_h2c) -> None:
    """Failed, no reason, but the printer shows a message."""
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0)
    tracker.apply_log_entry(log_entry("failed"))
    snapshot = tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0 + timedelta(seconds=2))
    assert snapshot.events == (PrintEvent.FAILED,) and snapshot.status is PrintStatus.FAILED


def test_no_verdict_from_bambuddy(raw_h2c) -> None:
    """Bambuddy stays silent: the event waits, then is inferred."""
    tracker = running_tracker(raw_h2c)
    assert tracker.update(state(raw_h2c, "FAILED"), T0).events == ()
    waiting = tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=10))
    assert waiting.events == () and waiting.status is PrintStatus.PRINTING and not waiting.active
    decided = tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=21))
    assert decided.events == (PrintEvent.CANCELLED,) and decided.status is PrintStatus.CANCELLED
    assert decided.last_result.source is ResultSource.INFERRED


def test_no_verdict_but_hms(raw_h2c) -> None:
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0)
    decided = tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0 + timedelta(seconds=21))
    assert decided.events == (PrintEvent.FAILED,) and decided.status is PrintStatus.FAILED


def test_one_change_to_the_final_state(raw_h2c) -> None:
    """Automations wait for "failed" or "cancelled": the state must not show one and then the other."""
    tracker = running_tracker(raw_h2c)
    seen = [tracker.update(state(raw_h2c, "FAILED"), T0).status]
    seen.append(tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=5)).status)
    tracker.apply_log_entry(log_entry("failed", "cloggedNozzle"))
    seen.append(tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=6)).status)
    seen.append(tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=60)).status)
    assert seen == [PrintStatus.PRINTING, PrintStatus.PRINTING, PrintStatus.FAILED, PrintStatus.FAILED]


def test_standing_notice_is_not_a_failure(raw_h2c) -> None:
    """Alpha shows "clean the laser module" for weeks. A job stopped on the printer's screen with that notice
    up is still a stop, not a failure."""
    notice = [
        {"code": "0x20041", "full_code": "0500040000020041", "severity": 2, "description": "Clean the laser module."}
    ]
    tracker = PrintTracker()
    tracker.update(state(raw_h2c, "IDLE", hms_errors=notice), T0 - minutes(40))
    tracker.update(state(raw_h2c, "RUNNING", hms_errors=notice), T0 - minutes(30))
    tracker.update(state(raw_h2c, "FAILED", hms_errors=notice), T0)
    tracker.apply_log_entry(log_entry("failed"))
    stopped = tracker.update(state(raw_h2c, "FAILED", hms_errors=notice), T0 + timedelta(seconds=2))
    assert stopped.status is PrintStatus.CANCELLED and stopped.events == (PrintEvent.CANCELLED,)

    # A message that appears during the job does count.
    tracker = PrintTracker()
    tracker.update(state(raw_h2c, "IDLE", hms_errors=notice), T0 - minutes(40))
    tracker.update(state(raw_h2c, "RUNNING", hms_errors=notice), T0 - minutes(30))
    tracker.update(state(raw_h2c, "FAILED", hms_errors=[*notice, *HMS]), T0)
    tracker.apply_log_entry(log_entry("failed"))
    failed = tracker.update(state(raw_h2c, "FAILED", hms_errors=[*notice, *HMS]), T0 + timedelta(seconds=2))
    assert failed.status is PrintStatus.FAILED and failed.events == (PrintEvent.FAILED,)


def test_reported_verdict_is_not_overwritten(raw_h2c) -> None:
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED", hms_errors=HMS), T0)
    tracker.apply_log_entry(log_entry("failed", "cloggedNozzle"))
    # The HMS message is cleared, the log is read again.
    tracker.update(state(raw_h2c, "FAILED"), T0 + minutes(1))
    tracker.apply_log_entry(log_entry("failed"))
    assert tracker.update(state(raw_h2c, "FAILED"), T0 + minutes(2)).status is PrintStatus.FAILED


def test_straight_to_idle_is_a_stop(raw_h2c) -> None:
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "IDLE"), T0)
    tracker.apply_print_complete({"status": "aborted"}, T0)
    snapshot = tracker.update(state(raw_h2c, "IDLE"), T0 + timedelta(seconds=1))
    assert snapshot.events == (PrintEvent.CANCELLED,)
    assert snapshot.status is PrintStatus.IDLE
    assert snapshot.last_result.result is JobResult.CANCELLED


def test_old_log_entry_is_not_this_job(raw_h2c) -> None:
    """The log still shows yesterday's failure when today's print is stopped."""
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED"), T0)
    tracker.apply_log_entry(log_entry("failed", "layerShift", ended=T0 - timedelta(days=1)))
    snapshot = tracker.update(state(raw_h2c, "FAILED"), T0 + timedelta(seconds=30))
    assert snapshot.status is PrintStatus.CANCELLED
    assert snapshot.events == (PrintEvent.CANCELLED,)


def test_after_restart_a_finished_line_does_not_explain_a_failure(raw_h2c) -> None:
    tracker = PrintTracker()
    tracker.update(state(raw_h2c, "FAILED"), T0)
    tracker.apply_log_entry(log_entry("completed", ended=T0 - timedelta(days=1)))
    snapshot = tracker.update(state(raw_h2c, "FAILED"), T0 + minutes(1))
    assert snapshot.status is PrintStatus.CANCELLED
    assert snapshot.last_result is None


def test_next_job_starts_clean(raw_h2c) -> None:
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FAILED"), T0)
    tracker.apply_print_complete({"status": "cancelled"}, T0)
    tracker.update(state(raw_h2c, "FAILED"), T0 + minutes(1))
    tracker.acknowledge()
    start = tracker.update(state(raw_h2c, "PREPARE"), T0 + minutes(30))
    assert start.events == (PrintEvent.STARTED,) and start.status is PrintStatus.PREPARING
    # The last result stays readable while the next job runs.
    assert start.last_result.result is JobResult.CANCELLED
    done = tracker.update(state(raw_h2c, "FINISH"), T0 + minutes(90))
    assert done.status is PrintStatus.FINISHED and done.events == (PrintEvent.FINISHED,)


def test_offline_and_back(raw_h2c) -> None:
    tracker = running_tracker(raw_h2c)
    gone = tracker.update(state(raw_h2c, "RUNNING", connected=False), T0)
    assert gone.status is PrintStatus.OFFLINE and not gone.active and gone.events == ()
    back = tracker.update(state(raw_h2c, "RUNNING"), T0 + minutes(2))
    assert back.status is PrintStatus.PRINTING and back.events == ()


def test_first_status_fires_nothing(raw_h2c) -> None:
    for gcode_state in ("RUNNING", "PAUSE", "FINISH", "FAILED", "IDLE"):
        assert PrintTracker().update(state(raw_h2c, gcode_state), T0).events == ()


def test_unknown_state(raw_h2c) -> None:
    assert PrintTracker().update(state(raw_h2c, "SOMETHING_NEW"), T0).status is PrintStatus.UNKNOWN
    never = PrinterState.from_api({"id": 1, "connected": True})
    assert PrintTracker().update(never, T0).status is PrintStatus.UNKNOWN


def test_auto_acknowledge_can_be_set(raw_h2c) -> None:
    never = PrintTracker(auto_acknowledge={})
    never.update(state(raw_h2c, "FAILED"), T0)
    never.apply_log_entry(log_entry("cancelled", "userCancelled", ended=T0))
    assert never.update(state(raw_h2c, "FAILED"), T0 + timedelta(days=9)).status is PrintStatus.CANCELLED

    quick = PrintTracker(auto_acknowledge={PrintStatus.FINISHED: minutes(30)})
    quick.update(state(raw_h2c, "RUNNING"), T0)
    quick.update(state(raw_h2c, "FINISH"), T0 + minutes(1))
    assert quick.update(state(raw_h2c, "FINISH"), T0 + minutes(30)).status is PrintStatus.FINISHED
    assert quick.update(state(raw_h2c, "FINISH"), T0 + minutes(31)).status is PrintStatus.IDLE


@pytest.mark.parametrize(
    ("status", "reason", "has_hms", "expected"),
    [
        ("completed", None, False, (JobResult.COMPLETED, ResultSource.REPORTED)),
        ("cancelled", "userCancelled", False, (JobResult.CANCELLED, ResultSource.REPORTED)),
        ("cancelled", "killSwitch", False, (JobResult.CANCELLED, ResultSource.REPORTED)),
        ("aborted", None, False, (JobResult.CANCELLED, ResultSource.REPORTED)),
        ("stopped", None, True, (JobResult.CANCELLED, ResultSource.REPORTED)),
        ("failed", "userCancelled", False, (JobResult.CANCELLED, ResultSource.REPORTED)),
        ("failed", "layerShift", False, (JobResult.FAILED, ResultSource.REPORTED)),
        ("failed", None, True, (JobResult.FAILED, ResultSource.REPORTED)),
        ("failed", None, False, (JobResult.CANCELLED, ResultSource.INFERRED)),
        ("FAILED", None, False, (JobResult.CANCELLED, ResultSource.INFERRED)),
        ("skipped", None, False, None),
        (None, None, False, None),
    ],
)
def test_classify(status, reason, has_hms, expected) -> None:
    assert classify(status, reason, has_hms) == expected


def test_acknowledged_before_the_print_log_knew_survives_a_restart(raw_h2c) -> None:
    # The plate is cleared minutes after the end, with only the time the end was seen here.
    tracker = running_tracker(raw_h2c)
    tracker.update(state(raw_h2c, "FINISH", progress=100.0), T0)
    assert tracker.acknowledge() is True
    key = tracker.acknowledged_key

    # After a restart the end carries the print log's time, a few seconds off: still the same end.
    again = PrintTracker()
    again.restore(key)
    again.update(state(raw_h2c, "FINISH", progress=100.0), T0 + minutes(9))
    again.apply_log_entry(log_entry("completed", ended=T0 - timedelta(seconds=20)))
    assert again.update(state(raw_h2c, "FINISH", progress=100.0), T0 + minutes(9)).status is PrintStatus.IDLE

    # The same job printed once more and ended an hour later is another end.
    later = PrintTracker()
    later.restore(key)
    later.update(state(raw_h2c, "FINISH", progress=100.0), T0 + minutes(70))
    later.apply_log_entry(log_entry("completed", ended=T0 + minutes(60)))
    assert later.update(state(raw_h2c, "FINISH", progress=100.0), T0 + minutes(70)).status is PrintStatus.FINISHED
