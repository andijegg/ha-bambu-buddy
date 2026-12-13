"""The print's state: idle, printing, finished, cancelled or failed.

The printer itself only knows FINISH and FAILED, and keeps either until the
next print. A print stopped by hand ends as FAILED too. This module adds what
is missing:

- `cancelled` as a state of its own. Bambuddy reports a stop that went
  through it as `cancelled`. A stop on the printer's own screen comes as
  `failed` without a reason and without an HMS message; that is taken as
  cancelled as well and marked as inferred.
- Acknowledging: an end state goes back to idle once the plate is reported
  clear, or by itself after a set time. Reported clear somewhere else
  (Bambuddy's own page, another app) counts too: Bambuddy then drops its
  `awaiting_plate_clear`.
- Events on every change, for automations.

No Home Assistant imports, no clock of its own: the caller passes `now`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from .models import PrinterState, PrintLogEntry


class PrintStatus(StrEnum):
    OFFLINE = "offline"
    IDLE = "idle"
    PREPARING = "preparing"
    PRINTING = "printing"
    PAUSED = "paused"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    FAILED = "failed"
    UNKNOWN = "unknown"


class JobResult(StrEnum):
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    FAILED = "failed"


class ResultSource(StrEnum):
    # Bambuddy said so.
    REPORTED = "reported"
    # Worked out here: failed, but no reason and no HMS message.
    INFERRED = "inferred"


class PrintEvent(StrEnum):
    STARTED = "started"
    PAUSED = "paused"
    RESUMED = "resumed"
    FINISHED = "finished"
    CANCELLED = "cancelled"
    FAILED = "failed"


# Two times for one job end, no further apart than this, are the same end.
SAME_END = timedelta(minutes=10)
ACTIVE_STATES = frozenset({"PREPARE", "SLICING", "RUNNING", "PAUSE"})
END_STATES = frozenset({"FINISH", "FAILED"})
_STATUS_BY_STATE = {
    "IDLE": PrintStatus.IDLE,
    "PREPARE": PrintStatus.PREPARING,
    "SLICING": PrintStatus.PREPARING,
    "RUNNING": PrintStatus.PRINTING,
    "PAUSE": PrintStatus.PAUSED,
    "FINISH": PrintStatus.FINISHED,
}
# What Bambuddy's print log and its `print_complete` message call a stop.
_CANCELLED_WORDS = frozenset({"cancelled", "canceled", "aborted", "stopped"})
_CANCELLED_REASONS = frozenset({"userCancelled", "killSwitch"})

# A cancelled print needs nobody at the printer; the others wait for the
# plate. None: never by itself.
DEFAULT_AUTO_ACKNOWLEDGE: Mapping[PrintStatus, timedelta | None] = {
    PrintStatus.CANCELLED: timedelta(minutes=10),
    PrintStatus.FINISHED: None,
    PrintStatus.FAILED: None,
}
# How long an end event waits for Bambuddy's verdict before it is inferred.
VERDICT_GRACE = timedelta(seconds=20)
# The log entry of the job that just ended may close this much before the
# start this tracker saw: the clocks of two machines differ.
_CLOCK_TOLERANCE = timedelta(seconds=90)


@dataclass(frozen=True, slots=True)
class LastResult:
    """How the last job ended."""

    result: JobResult
    source: ResultSource
    reason: str | None = None
    name: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: int | None = None
    filament_grams: float | None = None


def classify(status: str | None, reason: str | None, has_hms: bool) -> tuple[JobResult, ResultSource] | None:
    """Bambuddy's word for a job's end -> ours. None: nothing was printed."""
    word = (status or "").lower()
    if word == "completed":
        return JobResult.COMPLETED, ResultSource.REPORTED
    if word in _CANCELLED_WORDS or reason in _CANCELLED_REASONS:
        return JobResult.CANCELLED, ResultSource.REPORTED
    if word == "failed":
        if reason or has_hms:
            return JobResult.FAILED, ResultSource.REPORTED
        return JobResult.CANCELLED, ResultSource.INFERRED
    return None


def result_from_log(entry: PrintLogEntry, has_hms: bool = False) -> LastResult | None:
    verdict = classify(entry.status, entry.failure_reason, has_hms)
    if verdict is None:
        return None
    return LastResult(
        result=verdict[0],
        source=verdict[1],
        reason=entry.failure_reason,
        name=entry.name,
        started_at=entry.started_at,
        ended_at=entry.completed_at,
        duration_seconds=entry.duration_seconds,
        filament_grams=entry.filament_grams,
    )


@dataclass(frozen=True, slots=True)
class Snapshot:
    """What the entities show after an update."""

    status: PrintStatus
    # True while a job is being prepared, printed or paused.
    active: bool
    gcode_state: str | None
    last_result: LastResult | None
    events: tuple[PrintEvent, ...] = ()


class PrintTracker:
    """Follows one printer. Feed it every status, Bambuddy's `print_complete`
    messages and the newest print log entry; it answers with a Snapshot."""

    def __init__(
        self,
        auto_acknowledge: Mapping[PrintStatus, timedelta | None] = DEFAULT_AUTO_ACKNOWLEDGE,
    ) -> None:
        self._auto = dict(auto_acknowledge)
        self._previous: str | None = None
        # When this tracker saw the current job start / end.
        self._started_at: datetime | None = None
        self._ended_at: datetime | None = None
        # The verdict on the job that ended last, once known.
        self._result: LastResult | None = None
        # The last result worth showing: survives the next job's start.
        self._shown: LastResult | None = None
        self._acknowledged_key: str | None = None
        self._pending_since: datetime | None = None
        self._has_hms = False
        # Messages that were there before the job: they do not explain how it ended.
        self._old_messages: frozenset[str] = frozenset()
        self._last_status: PrintStatus | None = None
        self._job_name: str | None = None
        # Bambuddy's `awaiting_plate_clear` as last seen in this end state; None outside one.
        self._plate_waiting: bool | None = None

    # --- what the caller stores across restarts -------------------------

    @property
    def acknowledged_key(self) -> str | None:
        """Names the acknowledged job end; store it and pass it to `restore`."""
        return self._acknowledged_key

    def restore(self, acknowledged_key: str | None) -> None:
        self._acknowledged_key = acknowledged_key

    @property
    def awaiting_verdict(self) -> bool:
        """A job just ended as failed and Bambuddy has not said how: read the
        print log again soon."""
        return self._pending_since is not None

    def _end_key(self) -> str:
        ended = self._result.ended_at if self._result and self._result.ended_at else self._ended_at
        return f"{self._job_name or ''}|{ended.isoformat() if ended else ''}"

    def _is_acknowledged(self) -> bool:
        """The end shown now is the one that was acknowledged.

        The same end can carry two times: the moment it was seen here, and after a restart the
        one from the print log. A few minutes apart, with the same job name, is the same end.
        """
        key = self._acknowledged_key
        if key is None:
            return False
        now_key = self._end_key()
        if key == now_key:
            return True
        name, _, at = key.rpartition("|")
        now_name, _, now_at = now_key.rpartition("|")
        if name != now_name or not at or not now_at:
            return False
        try:
            return abs(datetime.fromisoformat(at) - datetime.fromisoformat(now_at)) <= SAME_END
        except (TypeError, ValueError):
            return False

    # --- input ----------------------------------------------------------

    def apply_log_entry(self, entry: PrintLogEntry | None) -> None:
        """The printer's newest print log entry."""
        if entry is None:
            return
        if self._started_at is not None:
            # A job was seen starting: an entry that closed before is the
            # previous job's and says nothing about this one.
            if entry.completed_at is None or entry.completed_at < self._started_at - _CLOCK_TOLERANCE:
                return
        elif self._previous == "FAILED" and (entry.status or "").lower() == "completed":
            # After a restart, on a failed printer: the log's last line is an
            # older, finished job. The failed one never got a line.
            return
        result = result_from_log(entry, self._has_hms)
        if result is not None:
            self._set_result(result)

    def apply_print_complete(self, data: Mapping[str, Any], now: datetime) -> None:
        """Bambuddy's WebSocket message at a job's end."""
        verdict = classify(data.get("status"), data.get("failure_reason"), self._has_hms)
        if verdict is None:
            return
        name = data.get("subtask_name") or data.get("filename") or self._job_name
        self._set_result(
            LastResult(
                result=verdict[0],
                source=verdict[1],
                reason=data.get("failure_reason"),
                name=name,
                started_at=self._started_at,
                ended_at=now,
            )
        )

    def _set_result(self, result: LastResult) -> None:
        # A reported verdict is never replaced by an inferred one.
        if (
            self._result is not None
            and self._result.source is ResultSource.REPORTED
            and result.source is ResultSource.INFERRED
        ):
            return
        self._result = result
        self._shown = result

    def acknowledge(self) -> bool:
        """The plate is clear: the end state goes back to idle. False if there
        is nothing to acknowledge."""
        if self._previous not in END_STATES:
            return False
        self._acknowledged_key = self._end_key()
        return True

    # --- the update -----------------------------------------------------

    def update(self, state: PrinterState, now: datetime) -> Snapshot:
        if not state.connected:
            # Keep what was known: the printer comes back in the same job.
            return Snapshot(PrintStatus.OFFLINE, False, state.gcode_state, self._shown)

        current = state.gcode_state
        previous = self._previous
        codes = frozenset(error.code or "" for error in state.hms_errors)
        if previous is None:
            # First sight, perhaps in the middle of a job: what is there now counts as old.
            self._old_messages = codes if current in ACTIVE_STATES else frozenset()
        self._has_hms = bool(codes - self._old_messages)
        if state.job_name:
            self._job_name = state.job_name
        events: list[PrintEvent] = []

        if previous is not None and current != previous:
            if current in ACTIVE_STATES and previous not in ACTIVE_STATES:
                events.append(PrintEvent.STARTED)
                self._started_at = now
                self._ended_at = None
                self._result = None
                self._acknowledged_key = None
                self._pending_since = None
                self._job_name = state.job_name
                # A standing notice ("clean the laser module") is no failure of the job that starts now.
                self._old_messages = codes
                self._has_hms = False
            elif previous == "RUNNING" and current == "PAUSE":
                events.append(PrintEvent.PAUSED)
            elif previous == "PAUSE" and current == "RUNNING":
                events.append(PrintEvent.RESUMED)
            elif previous in ACTIVE_STATES and current == "FINISH":
                self._ended_at = now
                events.append(PrintEvent.FINISHED)
            elif previous in ACTIVE_STATES and current in ("FAILED", "IDLE"):
                # FAILED, or straight to IDLE (Bambuddy calls that aborted):
                # the event waits for the verdict.
                self._ended_at = now
                self._pending_since = now
        self._previous = current

        # The plate was reported clear somewhere else: Bambuddy dropped its flag while the
        # printer stayed in the same end state. Only the change counts, not a flag that was
        # never set.
        if current in END_STATES:
            if self._plate_waiting and not state.awaiting_plate_clear:
                self._acknowledged_key = self._end_key()
            self._plate_waiting = state.awaiting_plate_clear
        else:
            self._plate_waiting = None

        if self._pending_since is not None:
            verdict = self._verdict(current, now)
            if verdict is not None:
                events.append(PrintEvent.CANCELLED if verdict is JobResult.CANCELLED else PrintEvent.FAILED)
                self._pending_since = None

        status = self._status(current, now)
        if self._pending_since is not None and self._last_status is not None:
            # The job just ended and Bambuddy has not said how. The state keeps its last value for these few
            # seconds, so automations see one change to the final state and never a guess that flips.
            status = self._last_status
        else:
            self._last_status = status
        return Snapshot(status, current in ACTIVE_STATES, current, self._shown, tuple(events))

    def _verdict(self, current: str | None, now: datetime) -> JobResult | None:
        """Cancelled or failed for a job that just ended; None while Bambuddy
        may still say."""
        if self._result is not None and self._result.result is not JobResult.COMPLETED:
            return self._result.result
        assert self._pending_since is not None
        if now - self._pending_since < VERDICT_GRACE:
            return None
        if current == "IDLE":
            # Straight from printing to idle is a stop.
            result = JobResult.CANCELLED
        else:
            result = JobResult.FAILED if self._has_hms else JobResult.CANCELLED
        self._set_result(
            LastResult(
                result=result,
                source=ResultSource.REPORTED if result is JobResult.FAILED else ResultSource.INFERRED,
                name=self._job_name,
                started_at=self._started_at,
                ended_at=self._ended_at,
            )
        )
        return result

    def _status(self, current: str | None, now: datetime) -> PrintStatus:
        if current is None:
            return PrintStatus.UNKNOWN
        status = self._failed_status() if current == "FAILED" else _STATUS_BY_STATE.get(current, PrintStatus.UNKNOWN)
        if current not in END_STATES:
            return status
        if self._is_acknowledged():
            return PrintStatus.IDLE
        delay = self._auto.get(status)
        ended = self._result.ended_at if self._result and self._result.ended_at else self._ended_at
        if delay is not None and ended is not None and now - ended >= delay:
            return PrintStatus.IDLE
        return status

    def _failed_status(self) -> PrintStatus:
        if self._result is not None and self._result.result is not JobResult.COMPLETED:
            return PrintStatus.CANCELLED if self._result.result is JobResult.CANCELLED else PrintStatus.FAILED
        # No verdict (yet): an HMS message means a real failure.
        return PrintStatus.FAILED if self._has_hms else PrintStatus.CANCELLED
