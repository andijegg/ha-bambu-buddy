"""The helper that updates Bambuddy, with a Docker that is not there."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

_SPEC = importlib.util.spec_from_file_location(
    "bambuddy_updater", Path(__file__).parent.parent / "updater" / "bambuddy_updater.py"
)
helper = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(helper)

IMAGE = "ghcr.io/maziggy/bambuddy:latest"


class Host(helper.Updater):
    """One host: which image runs, what the registry has, what the database says."""

    def __init__(self, folder: Path) -> None:
        super().__init__(
            helper.Config({"COMPOSE_DIR": str(folder), "HEALTH_TIMEOUT": "0", "MIN_FREE_GB": "0", "KEEP": "2"})
        )
        self.versions = {"old": "1.4.0", "new": "1.4.1"}
        self.tags = {IMAGE: "old"}
        self.registry, self.running, self.up = "new", "old", True
        self.broken: set[str] = set()
        self.log: list[str] = []
        self.person = {"permissions": ["printers:control"]}
        self.auth_on = True

    def _run(self, *args: str, timeout: int = 120) -> str:
        words = " ".join(args)
        self.log.append(words)
        if words.startswith("docker compose ps"):
            return "c1"
        if words.startswith("docker inspect"):
            return f"{self.running} {IMAGE}"
        if words.startswith("docker compose pull"):
            self.tags[IMAGE] = self.registry
        elif words.startswith("docker image inspect"):
            return self.tags[IMAGE]
        elif words.startswith("docker tag"):
            self.tags[args[3]] = args[2]
        elif words.startswith("docker compose stop"):
            self.up = False
        elif words.startswith("docker compose up"):
            self.running, self.up = self.tags[IMAGE], True
            if self.running == "new":  # a new version changes the database
                write(self.config.data_dir, "new")
        elif words.startswith("docker image ls"):
            return "\n".join(tag.rsplit(":", 1)[1] for tag in self.tags)
        elif words.startswith("docker image rm"):
            del self.tags[args[3]]
        return ""

    def _get(self, path: str, key: str | None = None) -> dict[str, object]:
        if not self.up:
            raise OSError
        if path.endswith("/version"):
            return {"version": self.versions[self.running]}
        if path.endswith("/auth/status"):
            return {"auth_enabled": self.auth_on}
        if path.endswith("/auth/me"):
            return self.person
        return {"status": "healthy"}

    def _wait_healthy(self) -> None:
        if self.running in self.broken:
            raise helper.UpdateError("not healthy")


def write(folder: Path, text: str) -> None:
    with sqlite3.connect(folder / "bambuddy.db") as db:
        db.execute("create table if not exists t (v)")
        db.execute("delete from t")
        db.execute("insert into t values (?)", (text,))
    db.close()


def read(folder: Path) -> str:
    db = sqlite3.connect(folder / "bambuddy.db")
    value = db.execute("select v from t").fetchone()[0]
    db.close()
    return value


@pytest.fixture
def host(tmp_path: Path) -> Host:
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / ".jwt_secret").write_text("s")
    write(tmp_path / "data", "old")
    return Host(tmp_path)


def backups(host: Host) -> list[Path]:
    return sorted(path for path in host.config.backup_dir.iterdir() if path.is_dir())


def test_update(host: Host) -> None:
    host._work("1.4.1")
    assert host.status() == {"state": "done", "step": None, "error": None, "version": "1.4.1"}
    (backup,) = backups(host)
    assert read(backup) == "old" and (backup / ".jwt_secret").read_text() == "s"
    # Only the one service is ever named.
    assert all(words.endswith(" bambuddy") for words in host.log if words.startswith("docker compose"))
    assert not (host.config.backup_dir / ".running").exists()


def test_a_version_that_does_not_start_goes_back(host: Host) -> None:
    host.broken = {"new"}
    host._work("1.4.1")
    assert host.status()["state"] == "failed" and "old one is running again" in host.status()["error"]
    assert host.running == "old" and host.up and host.tags[IMAGE] == "old"
    assert read(host.config.data_dir) == "old"


def test_a_failed_backup_starts_the_old_version(host: Host) -> None:
    (host.config.data_dir / "bambuddy.db").write_bytes(b"not a database" * 100)
    host._work("1.4.1")
    assert host.status()["state"] == "failed"
    assert host.running == "old" and host.up and host.tags[IMAGE] == "old"


def test_the_image_is_not_there_yet(host: Host) -> None:
    host.registry = "old"
    host._work("1.4.1")
    assert "no Docker image for 1.4.1 yet" in host.status()["error"]
    assert not any("stop" in words for words in host.log)


def test_only_own_backups_and_images_go(host: Host) -> None:
    host.config.backup_dir.mkdir()
    for name in ("20260101-000000", "20260102-000000", "by-hand"):
        (host.config.backup_dir / name).mkdir()
        host.tags[f"ghcr.io/maziggy/bambuddy:before-update-{name}"] = "x"
    host.tags["ghcr.io/maziggy/bambuddy:mine"] = "old"
    host._work(None)
    names = [path.name for path in backups(host)]
    assert "by-hand" in names and "20260101-000000" not in names and "20260102-000000" in names
    assert "ghcr.io/maziggy/bambuddy:mine" in host.tags


def test_cut_short(host: Host) -> None:
    host.config.backup_dir.mkdir()
    (host.config.backup_dir / ".running").write_text("x")
    host.up = False
    host.recover()
    assert host.up and host.status()["state"] == "failed"


def test_who_may_ask(host: Host) -> None:
    assert host.may_ask("good") and not host.may_ask("")
    host.person = {"permissions": ["printers:read"]}
    assert not host.may_ask("good")
    host.auth_on = False
    assert host.may_ask("")
    # While Bambuddy is away only the key that started it counts.
    host._state["state"], host._starter, host.up = "running", helper.hashlib.sha256(b"good").digest(), False
    assert host.may_ask("good") and not host.may_ask("other")
    assert host.start(None, "good") is False
