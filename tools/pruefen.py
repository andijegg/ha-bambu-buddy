"""Read-only check against a real Bambuddy.

    BAMBU_URL=http://host:8050 BAMBU_KEY=bb_... python tools/pruefen.py

Sends no command to a printer. Prints no key and no token.
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from custom_components.bambu_buddy.api import BambuClient, BambuError, PrintTracker


async def main() -> int:
    url, key = os.environ.get("BAMBU_URL"), os.environ.get("BAMBU_KEY")
    if not url or not key:
        print("BAMBU_URL and BAMBU_KEY must be set")
        return 2
    async with aiohttp.ClientSession() as session:
        client = BambuClient(session, url, key)
        try:
            print(
                "healthy:",
                await client.health(),
                "| version:",
                await client.version(),
                "| auth on:",
                await client.auth_enabled(),
            )
            info = await client.key_info()
            print(
                "key: admin",
                info.is_admin,
                "|",
                len(info.permissions),
                "permissions",
                "| control:",
                "printers:control" in info.permissions,
                "| websocket:",
                "websocket:connect" in info.permissions,
                "| camera:",
                "camera:view" in info.permissions,
            )
            printers = await client.printers()
            states = await client.statuses([printer.id for printer in printers])
            now = datetime.now(UTC)
            for printer in printers:
                single = await client.status(printer.id)
                state = states[printer.id]
                tracker = PrintTracker()
                tracker.update(state, now)
                last = await client.last_print(printer.id)
                tracker.apply_log_entry(last)
                snapshot = tracker.update(state, now)
                result = snapshot.last_result
                print(
                    f"{printer.id} {printer.name} ({printer.model}): printer says {state.gcode_state},"
                    f" we say {snapshot.status.value}, active {snapshot.active},"
                    f" bulk=single {state.gcode_state == single.gcode_state},"
                    f" ams {[unit.label for unit in state.ams]},"
                    f" hms {len(state.hms_errors)}, plate {state.awaiting_plate_clear}"
                )
                if last is not None:
                    print(f"   log: {last.status} / {last.failure_reason} / {last.name} / ended {last.completed_at}")
                if result is not None:
                    print(f"   result: {result.result.value} ({result.source.value})")
            print("websocket token:", "received" if await client.websocket_token() else "none")
            token = await client.camera_token()
            print("camera token:", "received" if token else "none")
            for printer in printers:
                try:
                    picture = await client.camera_snapshot(printer.id, token)
                    jpeg = bool(picture and picture[:2] == b"\xff\xd8")
                    print(f"   camera {printer.id}: {len(picture or b'')} bytes, jpeg {jpeg}")
                except BambuError as err:
                    print(f"   camera {printer.id}: {type(err).__name__}")
                cover = await client.cover(printer.id)
                print(f"   cover {printer.id}:", f"{len(cover[0])} bytes, {cover[1]}" if cover else "none")
            maintenance = await client.maintenance()
            print(
                "maintenance:",
                {pid: (m.state, round(m.print_hours or 0, 1), len(m.tasks)) for pid, m in maintenance.items()},
            )
            firmware = await client.firmware()
            print("firmware:", {pid: (f.current, f.update_available) for pid, f in firmware.items()})
            queue = await client.queue()
            print("queue:", len(queue), "items,", sum(item.status == "pending" for item in queue), "pending")
            stats = await client.statistics()
            print(
                "statistics:",
                stats.total_prints,
                "prints,",
                stats.cancelled_prints,
                "cancelled,",
                stats.print_hours,
                "h",
            )
            update = await client.server_update()
            print("bambuddy update:", update.current, "->", update.latest, update.update_available)
            cloud = await client.cloud_status()
            print(
                "bambu account: connected",
                cloud.connected,
                "| expired",
                cloud.expired,
                "| makerworld",
                cloud.can_download,
            )
            state = states[printers[0].id]
            print(
                f"first printer: fans {state.fans}, airduct {state.airduct_mode}, options {len(state.print_options)},",
                f"rack {[n.label for n in state.nozzle_rack if n.in_rack]},",
                f"nozzles {[(n.type, n.diameter) for n in state.nozzles]}, active extruder {state.active_extruder}",
            )
        except BambuError as err:
            print("FAILED:", type(err).__name__, err)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
