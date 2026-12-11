"""Errors of the Bambuddy client."""

from __future__ import annotations


class BambuError(Exception):
    """Base class of everything this package raises."""


class BambuConnectionError(BambuError):
    """Bambuddy did not answer: wrong address, down, or timed out."""


class BambuAuthError(BambuError):
    """Bambuddy refused the key (401): unknown, disabled or expired."""


class BambuPermissionError(BambuError):
    """The key is known but may not do this (403)."""


class BambuNotFoundError(BambuError):
    """Bambuddy does not know the printer or item (404)."""


class BambuApiError(BambuError):
    """Any other answer that is not a success."""

    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"Bambuddy answered {status}: {detail}")
        self.status = status
        self.detail = detail
