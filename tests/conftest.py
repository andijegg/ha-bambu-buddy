"""Shared helpers: the recorded answers of three real printers."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

FIXTURES = Path(__file__).parent / "fixtures"


def load(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


@pytest.fixture
def raw_h2c() -> dict[str, Any]:
    return load("status_h2c_failed.json")


@pytest.fixture
def raw_p1s() -> dict[str, Any]:
    return load("status_p1s_finish.json")


@pytest.fixture
def raw_a1mini() -> dict[str, Any]:
    return load("status_a1mini_idle.json")


def with_state(raw: dict[str, Any], state: str, **changes: Any) -> dict[str, Any]:
    """A recorded status in another state."""
    data = copy.deepcopy(raw)
    data["state"] = state
    data.update(changes)
    return data
