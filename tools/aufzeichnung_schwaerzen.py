"""Turn raw Bambuddy answers into test fixtures without private data.

Usage: python tools/aufzeichnung_schwaerzen.py <folder with raw .json> tests/fixtures

Serial numbers, RFID ids, addresses and account data are replaced by stable
stand-ins: the same input always gives the same output, so references between
files (printer list <-> status) stay intact.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

# raw file name -> fixture name
FILES = {
    "printers_.json": "printers.json",
    "printers_1_status.json": "status_h2c_failed.json",
    "printers_2_status.json": "status_p1s_finish.json",
    "printers_3_status.json": "status_a1mini_idle.json",
    "bulk_printer-statuses_ids_1_2_3.json": "bulk_statuses.json",
    "print-log__printer_id_1_limit_5.json": "print_log_h2c.json",
    "print-log__printer_id_2_limit_3.json": "print_log_p1s.json",
    "print-log__printer_id_3_limit_3.json": "print_log_a1mini.json",
    "auth_me.json": "auth_me.json",
    "auth_status.json": "auth_status.json",
    "updates_version.json": "version.json",
    "maintenance_overview.json": "maintenance.json",
    "firmware_updates.json": "firmware.json",
    "queue_.json": "queue.json",
    "archives_stats.json": "statistics.json",
    "updates_check.json": "update_check.json",
    "cloud_status.json": "cloud_status.json",
    "makerworld_status.json": "makerworld_status.json",
}

SERIAL_KEYS = {"serial_number", "serial", "sn"}
ID_KEYS = {"tag_uid", "tray_uuid"}
DROP_TO = {
    "ip_address": "192.0.2.10",
    "email": None,
    "username": "tester",
    "created_by_username": None,
    "access_code": "00000000",
}


def _stand_in(value: str, length: int) -> str:
    return hashlib.sha256(value.encode()).hexdigest().upper()[:length]


def scrub(node):
    if isinstance(node, list):
        return [scrub(item) for item in node]
    if not isinstance(node, dict):
        return node
    out = {}
    for key, value in node.items():
        if key in DROP_TO:
            out[key] = DROP_TO[key]
        elif key in SERIAL_KEYS and isinstance(value, str) and value not in ("", "N/A"):
            out[key] = "SN" + _stand_in(value, 13)
        elif key in ID_KEYS and isinstance(value, str) and value:
            out[key] = _stand_in(value, len(value))
        else:
            out[key] = scrub(value)
    return out


def main(source: Path, target: Path) -> int:
    target.mkdir(parents=True, exist_ok=True)
    missing = []
    for raw_name, fixture_name in FILES.items():
        raw = source / raw_name
        if not raw.exists():
            missing.append(raw_name)
            continue
        data = scrub(json.loads(raw.read_text(encoding="utf-8")))
        text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True)
        # Anything that still looks like an address of the home network.
        text = re.sub(r"\b192\.168\.\d+\.\d+\b", "192.0.2.10", text)
        (target / fixture_name).write_text(text + "\n", encoding="utf-8")
        print(f"{fixture_name}: {len(text)} characters")
    if missing:
        # Several folders of recordings feed one set of fixtures.
        print("not in this folder:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
