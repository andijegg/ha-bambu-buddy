"""An empty plate, seen by a sensor (a camera classifier such as Frigate's
state classification, or anything else that knows) or by a model that looks
at the camera picture.

The sensor does the looking. This module decides when its word counts: the
print has ended, the sensor has seen the print on the plate since then, and
it has reported the empty state without a break for the set time. A sensor
that says "empty" from the start is not trusted: it may be stuck, or it was
never trained on this print.

No Home Assistant imports, no clock of its own: the caller passes `now`.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

_NO_WORD = frozenset({"", "unknown", "unavailable", "none"})


class PlateWatch:
    """One printer's plate sensor."""

    def __init__(self, empty_state: str, hold: timedelta) -> None:
        self._empty = empty_state.strip().lower()
        self._hold = hold
        self._seen_occupied = False
        self._empty_since: datetime | None = None

    def update(self, waiting: bool, sensor_state: str | None, now: datetime) -> bool:
        """True once: the plate counts as cleared now.

        waiting: the print has ended and nobody has reported the plate clear.
        """
        if not waiting:
            self._seen_occupied = False
            self._empty_since = None
            return False
        word = (sensor_state or "").strip().lower()
        if word in _NO_WORD:
            # No word is no evidence either way; the hold starts again.
            self._empty_since = None
            return False
        if word != self._empty:
            self._seen_occupied = True
            self._empty_since = None
            return False
        if not self._seen_occupied:
            return False
        if self._empty_since is None:
            self._empty_since = now
        if now - self._empty_since < self._hold:
            return False
        self._seen_occupied = False
        self._empty_since = None
        return True


PLATE_STATES = ("empty", "occupied", "unclear")
PLATE_TYPES = ("build_plate", "laser_platform", "cutting_mat", "rotary", "none", "unclear")


@dataclass(frozen=True, slots=True)
class PlateView:
    """What a look at the camera picture found."""

    plate: str
    plate_type: str
    confidence: int
    note: str
    at: datetime

    @classmethod
    def from_answer(cls, answer: Mapping[str, Any], at: datetime) -> PlateView:
        """Reads a model's answer; what is missing or made up becomes "unclear"."""
        plate = str(answer.get("plate") or "").strip().lower()
        plate_type = str(answer.get("plate_type") or "").strip().lower()
        try:
            confidence = max(0, min(100, int(float(answer.get("confidence") or 0))))
        except (TypeError, ValueError):
            confidence = 0
        return cls(
            plate=plate if plate in PLATE_STATES else "unclear",
            plate_type=plate_type if plate_type in PLATE_TYPES else "unclear",
            confidence=confidence,
            note=str(answer.get("note") or "").strip()[:250],
            at=at,
        )


class PlateLooks:
    """When to look at one printer's plate, and when the looks say it is clear.

    A look is due when the print has ended, then at each interval while the
    plate still waits. The plate counts as cleared after `needed` looks in a
    row that found it empty with at least `min_confidence`.

    With `by_presence` nobody is asked for nothing: somebody has to come and
    take the print off. A look is then due only once somebody was in the room
    after the print ended and has left again for `away`; one visit, one look,
    and a second one shortly after to confirm a plate found empty.
    """

    def __init__(
        self,
        interval: timedelta,
        needed: int = 2,
        min_confidence: int = 70,
        by_presence: bool = False,
        away: timedelta = timedelta(seconds=45),
        confirm: timedelta = timedelta(seconds=20),
    ) -> None:
        self._by_presence = by_presence
        self._away = away
        self._confirm = confirm
        self._since: datetime | None = None
        self._interval = interval
        self._needed = needed
        self._min_confidence = min_confidence
        self._last: datetime | None = None
        self._empties = 0

    def due(
        self,
        waiting: bool,
        now: datetime,
        present: bool = False,
        left: datetime | None = None,
        other_present: bool = False,
        other_left: datetime | None = None,
    ) -> bool:
        """True when a look should start now; the caller then starts one.

        `present`: the main sensor (a camera that sees a person) has somebody in the room now.
        `left`: when it last saw the room left. `other_...`: the same from the sensors that only
        stand in (a presence sensor, which holds on for minutes): they count only when the main
        sensor has seen no visit. All of them only count with `by_presence`.
        """
        if not waiting:
            self._last = None
            self._since = None
            self._empties = 0
            return False
        if self._by_presence:
            if self._since is None:
                self._since = now
            if present:
                return False
            mark = self._last or self._since
            visit = left if left is not None and left > mark else None
            if visit is None:
                # A plate just found empty gets its second look, whoever is said to be in the room.
                if self._empties and self._last is not None and now - self._last >= self._confirm:
                    self._last = now
                    return True
                # The main sensor saw nobody come and go: the stand-ins decide.
                if other_present:
                    return False
                visit = other_left if other_left is not None and other_left > mark else None
            if visit is None or now - visit < self._away:
                return False
            self._last = now
            return True
        if self._last is not None and now - self._last < self._interval:
            return False
        self._last = now
        return True

    def result(self, view: PlateView | None) -> bool:
        """Takes a look's finding (None: no picture, no answer). True once: cleared."""
        if view is None or view.plate != "empty" or view.confidence < self._min_confidence:
            self._empties = 0
            return False
        self._empties += 1
        if self._empties < self._needed:
            return False
        self._empties = 0
        return True
