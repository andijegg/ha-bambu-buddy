"""An empty plate, seen by a sensor: a camera classifier (Frigate's state
classification, an AI vision helper) or anything else that knows.

The sensor does the looking. This module decides when its word counts: the
print has ended, the sensor has seen the print on the plate since then, and
it has reported the empty state without a break for the set time. A sensor
that says "empty" from the start is not trusted: it may be stuck, or it was
never trained on this print.

No Home Assistant imports, no clock of its own: the caller passes `now`.
"""

from __future__ import annotations

from datetime import datetime, timedelta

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
