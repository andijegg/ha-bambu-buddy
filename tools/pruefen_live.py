"""Listen to a real Bambuddy's live connection for a while. Read-only.

BAMBU_URL=http://host:8050 BAMBU_KEY=bb_... python tools/pruefen_live.py [seconds]
"""

from __future__ import annotations

import asyncio
import os
import sys
from collections import Counter
from pathlib import Path

import aiohttp

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from custom_components.bambu_buddy.api import BambuClient, BambuError
from custom_components.bambu_buddy.api.live import listen


async def main(seconds: float) -> int:
    url, key = os.environ.get("BAMBU_URL"), os.environ.get("BAMBU_KEY")
    if not url or not key:
        print("BAMBU_URL and BAMBU_KEY must be set")
        return 2
    kinds: Counter[str] = Counter()
    fields: dict[str, set[str]] = {}

    def on_message(message: dict) -> None:
        kind = str(message.get("type"))
        kinds[f"{kind} (printer {message.get('printer_id')})"] += 1
        data = message.get("data")
        if isinstance(data, dict):
            fields.setdefault(kind, set()).update(data)

    async with aiohttp.ClientSession() as session:
        client = BambuClient(session, url, key)
        try:
            await asyncio.wait_for(
                listen(session, client, on_message, lambda: print("connected"), ping_interval=5), timeout=seconds
            )
            print("Bambuddy closed the connection")
        except TimeoutError:
            print(f"listened for {seconds:.0f} s")
        except BambuError as err:
            print("FAILED:", type(err).__name__, err)
            return 1
    for kind, count in sorted(kinds.items()):
        print(f"  {count:3d} x {kind}")
    for kind, names in fields.items():
        print(f"  {kind}: {len(names)} fields, state field present: {'state' in names}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(float(sys.argv[1]) if len(sys.argv) > 1 else 20)))
