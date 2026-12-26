#!/usr/bin/env python3
"""Updates a Bambuddy that runs with Docker Compose, when Home Assistant asks for it.

Runs on the Docker host, next to Bambuddy, not in a container. Standard library only.
One update: pull the image, stop Bambuddy, back up its database, start the new image, wait until it is
healthy. If it does not get healthy, the old image and the old database come back.

Who may ask: only the addresses in ALLOW, and only with a Bambuddy API key that may control printers. The key
is checked with Bambuddy itself; nothing is stored here.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# The database with its journal, the secrets it is encrypted with, and what is set up by hand.
BACKUP_ITEMS = (
    "bambuddy.db",
    "bambuddy.db-wal",
    "bambuddy.db-shm",
    ".jwt_secret",
    ".mfa_encryption_key",
    "virtual_printer",
    "plate_calibration",
)
DATABASE_FILES = BACKUP_ITEMS[:3]
BACKUP_NAME = re.compile(r"^\d{8}-\d{6}$")
TAG_PREFIX = "before-update-"


class UpdateError(Exception):
    """Why an update did not happen, in words for a person."""


class Config:
    def __init__(self, env: dict[str, str]) -> None:
        self.compose_dir = Path(env.get("COMPOSE_DIR", "/opt/bambuddy"))
        self.service = env.get("SERVICE", "bambuddy")
        self.data_dir = Path(env.get("DATA_DIR") or self.compose_dir / "data")
        self.backup_dir = Path(env.get("BACKUP_DIR") or self.compose_dir / "backups")
        self.url = env.get("BAMBUDDY_URL", "http://127.0.0.1:8000").rstrip("/")
        self.listen = env.get("LISTEN", "127.0.0.1")
        self.port = int(env.get("PORT", "8056"))
        self.allow = frozenset(item.strip() for item in env.get("ALLOW", "127.0.0.1").split(",") if item.strip())
        self.keep = max(1, int(env.get("KEEP", "3")))
        self.pull_timeout = int(env.get("PULL_TIMEOUT", "1200"))
        self.health_timeout = int(env.get("HEALTH_TIMEOUT", "300"))
        self.min_free_gb = float(env.get("MIN_FREE_GB", "4"))


def version_key(text: str | None) -> str:
    return (text or "").strip().lstrip("vV").lstrip(".")


class Updater:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._state: dict[str, object] = {"state": "idle", "step": None, "error": None, "version": None}
        # The key that started the running update: Bambuddy cannot be asked while it is down.
        self._starter: bytes | None = None
        self._marker = config.backup_dir / ".running"

    # --- what is outside ------------------------------------------------

    def _run(self, *args: str, timeout: int = 120) -> str:
        try:
            done = subprocess.run(
                args, cwd=self.config.compose_dir, capture_output=True, text=True, timeout=timeout, check=False
            )
        except subprocess.TimeoutExpired as err:
            raise UpdateError(f"{' '.join(args[:3])} took longer than {timeout} s") from err
        if done.returncode:
            lines = [line.strip() for line in (done.stderr or done.stdout).splitlines() if line.strip()]
            raise UpdateError(f"{' '.join(args[:3])}: {lines[-1][:200] if lines else done.returncode}")
        return done.stdout.strip()

    def _compose(self, *args: str, timeout: int = 120) -> str:
        return self._run("docker", "compose", *args, timeout=timeout)

    def _get(self, path: str, key: str | None = None) -> dict[str, object]:
        request = urllib.request.Request(self.config.url + path, headers={"X-API-Key": key} if key else {})
        with urllib.request.urlopen(request, timeout=8) as answer:
            data = json.loads(answer.read())
        return data if isinstance(data, dict) else {}

    def bambuddy_version(self) -> str | None:
        try:
            return str(self._get("/api/v1/updates/version").get("version") or "") or None
        except (OSError, ValueError):
            return None

    # --- who may ask ----------------------------------------------------

    def may_ask(self, key: str) -> bool:
        digest = hashlib.sha256(key.encode()).digest()
        if self._starter is not None and self.status()["state"] == "running":
            return hmac.compare_digest(digest, self._starter)
        # Without authentication Bambuddy answers everybody; then ALLOW alone decides.
        if self._get("/api/v1/auth/status").get("auth_enabled") is False:
            return True
        if not key:
            return False
        try:
            person = self._get("/api/v1/auth/me", key)
        except urllib.error.HTTPError as err:
            if err.code in (401, 403):
                return False
            raise
        permissions = person.get("permissions")
        return bool(person.get("is_admin")) or (isinstance(permissions, list) and "printers:control" in permissions)

    # --- the update -----------------------------------------------------

    def status(self) -> dict[str, object]:
        with self._lock:
            return dict(self._state)

    def _set(self, **changes: object) -> None:
        with self._lock:
            self._state.update(changes)
        print(" ".join(f"{key}={value}" for key, value in changes.items() if value is not None), flush=True)

    def start(self, version: str | None, key: str) -> bool:
        """False: one is running already."""
        with self._lock:
            if self._state["state"] == "running":
                return False
            self._state = {"state": "running", "step": "pull", "error": None, "version": None}
            self._starter = hashlib.sha256(key.encode()).digest()
        threading.Thread(target=self._work, args=(version,), daemon=False).start()
        return True

    def _work(self, wanted: str | None) -> None:
        try:
            self.update(wanted)
        except UpdateError as err:
            self._set(state="failed", step=None, error=str(err), version=self.bambuddy_version())
        except Exception as err:  # the next call must not find it running for ever
            self._set(state="failed", step=None, error=f"{type(err).__name__}: {err}", version=self.bambuddy_version())
        else:
            self._set(state="done", step=None, version=self.bambuddy_version())

    def update(self, wanted: str | None) -> None:
        config = self.config
        config.backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        free = shutil.disk_usage(config.backup_dir).free / 1e9
        if free < config.min_free_gb:
            raise UpdateError(f"only {free:.1f} GB free, {config.min_free_gb:g} GB needed")
        container = self._compose("ps", "-a", "-q", config.service).splitlines()
        if len(container) != 1:
            raise UpdateError(f"service {config.service} is not set up in {config.compose_dir}")
        old_image, image_name = self._run(
            "docker", "inspect", "-f", "{{.Image}} {{.Config.Image}}", container[0]
        ).split(" ", 1)

        self._set(step="pull")
        self._compose("pull", "-q", config.service, timeout=config.pull_timeout)
        new_image = self._run("docker", "image", "inspect", "-f", "{{.Id}}", image_name)
        if new_image == old_image:
            running = self.bambuddy_version()
            if wanted and version_key(running) != version_key(wanted):
                raise UpdateError(f"there is no Docker image for {wanted} yet ({image_name} is still {running})")
            return

        stamp = time.strftime("%Y%m%d-%H%M%S")
        repository = image_name.split("@")[0]
        if ":" in repository.rsplit("/", 1)[-1]:
            repository = repository.rsplit(":", 1)[0]
        self._run("docker", "tag", old_image, f"{repository}:{TAG_PREFIX}{stamp}")
        self._marker.write_text(stamp)
        self._set(step="backup")
        try:
            self._compose("stop", config.service)
            backup = self._back_up(stamp)
        except Exception:
            # Nothing has changed yet: the old image starts again.
            self._run("docker", "tag", old_image, image_name)
            self._up()
            self._marker.unlink(missing_ok=True)
            raise
        self._set(step="start")
        try:
            self._up()
            self._wait_healthy()
        except Exception as err:
            self._set(step="rollback")
            self._roll_back(old_image, image_name, backup)
            self._marker.unlink(missing_ok=True)
            raise UpdateError(f"the new version did not start ({err}); the old one is running again") from err
        self._marker.unlink(missing_ok=True)
        self._prune(repository)
        running = self.bambuddy_version()
        if wanted and version_key(running) != version_key(wanted):
            raise UpdateError(f"{running} is running now, not {wanted}")

    def _up(self) -> None:
        self._compose("up", "-d", "--no-deps", "--pull", "never", self.config.service, timeout=180)

    def _back_up(self, stamp: str) -> Path:
        target = self.config.backup_dir / stamp
        target.mkdir(mode=0o700)
        for name in BACKUP_ITEMS:
            source = self.config.data_dir / name
            if source.is_dir():
                shutil.copytree(source, target / name, symlinks=True)
            elif source.exists():
                shutil.copy2(source, target / name)
                owner = source.stat()
                os.chown(target / name, owner.st_uid, owner.st_gid)
        database = target / "bambuddy.db"
        if not database.exists():
            raise UpdateError(f"no database in {self.config.data_dir}")
        # Checked on a copy of its own: opening it folds the journal in.
        with sqlite3.connect(database) as connection:
            answer = connection.execute("pragma quick_check").fetchone()[0]
        connection.close()
        if answer != "ok":
            raise UpdateError(f"the backup of the database is damaged: {str(answer)[:100]}")
        return target

    def _wait_healthy(self) -> None:
        end = time.monotonic() + self.config.health_timeout
        while time.monotonic() < end:
            try:
                if self._get("/health").get("status") == "healthy" and self.bambuddy_version():
                    return
            except (OSError, ValueError):
                pass
            time.sleep(1)
        raise UpdateError(f"not healthy after {self.config.health_timeout} s")

    def _roll_back(self, old_image: str, image_name: str, backup: Path) -> None:
        self._compose("stop", self.config.service)
        for name in DATABASE_FILES:
            target, saved = self.config.data_dir / name, backup / name
            target.unlink(missing_ok=True)
            if saved.exists():
                shutil.copy2(saved, target)
                owner = saved.stat()
                os.chown(target, owner.st_uid, owner.st_gid)
        self._run("docker", "tag", old_image, image_name)
        self._up()
        self._wait_healthy()

    def _prune(self, repository: str) -> None:
        """Only what this program made itself, and never the newest ones."""
        made = sorted(path for path in self.config.backup_dir.iterdir() if BACKUP_NAME.match(path.name))
        for path in made[: -self.config.keep]:
            shutil.rmtree(path, ignore_errors=True)
        tags = self._run("docker", "image", "ls", "--format", "{{.Tag}}", repository).split()
        ours = sorted(tag for tag in tags if tag.startswith(TAG_PREFIX))
        for tag in ours[: -self.config.keep]:
            try:
                self._run("docker", "image", "rm", f"{repository}:{tag}")
            except UpdateError as err:
                print(f"old image not removed: {err}", flush=True)

    def recover(self) -> None:
        """The host went down in the middle of an update: Bambuddy may be stopped."""
        if not self._marker.exists():
            return
        print("an update was cut short, starting Bambuddy", flush=True)
        self._up()
        self._marker.unlink(missing_ok=True)
        self._set(state="failed", error="the update was cut short; see the backup folder")


class Handler(BaseHTTPRequestHandler):
    updater: Updater
    timeout = 15

    def log_message(self, *args: object) -> None:
        pass

    def _answer(self, code: int, content: dict[str, object]) -> None:
        body = json.dumps(content).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _refused(self) -> bool:
        if self.client_address[0] not in self.updater.config.allow:
            self._answer(403, {"detail": "this address may not ask"})
            return True
        try:
            allowed = self.updater.may_ask(self.headers.get("X-API-Key") or "")
        except (OSError, ValueError):
            self._answer(503, {"detail": "Bambuddy does not answer, the key cannot be checked"})
            return True
        if not allowed:
            self._answer(401, {"detail": "the API key may not do this"})
        return not allowed

    def do_GET(self) -> None:
        if self.path != "/api/v1/status":
            return self._answer(404, {"detail": "not found"})
        if not self._refused():
            self._answer(200, {"service": "bambuddy-updater", **self.updater.status()})

    def do_POST(self) -> None:
        if self.path != "/api/v1/update":
            return self._answer(404, {"detail": "not found"})
        if self._refused():
            return
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 <= length <= 1000:
                raise ValueError
            asked = json.loads(self.rfile.read(length) or b"{}")
            version = asked.get("version")
            if version is not None and not re.fullmatch(r"[\w.+-]{1,40}", version):
                raise ValueError
        except (AttributeError, TypeError, ValueError):
            return self._answer(400, {"detail": "bad request"})
        if self.updater.start(version, self.headers.get("X-API-Key") or ""):
            self._answer(202, self.updater.status())
        else:
            self._answer(409, {"detail": "an update is running"})


def main() -> None:
    config = Config(dict(os.environ))
    Handler.updater = Updater(config)
    Handler.updater.recover()
    print(f"bambuddy-updater on {config.listen}:{config.port} for {config.compose_dir}", flush=True)
    ThreadingHTTPServer((config.listen, config.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
