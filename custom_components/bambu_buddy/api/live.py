"""Bambuddy's WebSocket: it tells of every change at once.

The messages' own data is not used for the entities: it lacks fields the
status has. A message only says "read this printer now".
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import aiohttp

from .client import BambuClient
from .errors import BambuAuthError, BambuConnectionError

# Bambuddy closes with this when the token is missing, invalid or expired.
CLOSE_UNAUTHORIZED = 4401
# Bambuddy sends nothing by itself while nothing changes: ask.
PING_INTERVAL = 30
# This many pings without any message: the connection is dead.
MAX_SILENT_PINGS = 2

# What says that a printer's state changed.
PRINTER_MESSAGES = frozenset({"printer_status", "print_start", "print_complete", "plate_not_empty"})


async def listen(
    session: aiohttp.ClientSession,
    client: BambuClient,
    on_message: Callable[[dict[str, Any]], None],
    on_connected: Callable[[], None] | None = None,
    ping_interval: float = PING_INTERVAL,
) -> None:
    """Connect and hand every message to `on_message` until the socket ends.

    Returns when Bambuddy closes in order. Raises BambuAuthError when the
    token is refused, BambuConnectionError for everything else.
    """
    params = {"token": await client.websocket_token()} if client.has_key else None
    try:
        async with session.ws_connect(client.websocket_url(), params=params, ssl=client.ssl, heartbeat=None) as socket:
            if on_connected is not None:
                on_connected()
            silent = 0
            while True:
                try:
                    message = await socket.receive(timeout=ping_interval)
                except TimeoutError:
                    silent += 1
                    if silent > MAX_SILENT_PINGS:
                        raise BambuConnectionError("no answer on the live connection") from None
                    await socket.send_json({"type": "ping"})
                    continue
                silent = 0
                if message.type is aiohttp.WSMsgType.TEXT:
                    try:
                        data = json.loads(message.data)
                    except ValueError:
                        continue
                    if isinstance(data, dict) and data.get("type") != "pong":
                        on_message(data)
                elif message.type in (aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.CLOSING, aiohttp.WSMsgType.CLOSED):
                    if socket.close_code == CLOSE_UNAUTHORIZED:
                        raise BambuAuthError("live connection refused")
                    return
                elif message.type is aiohttp.WSMsgType.ERROR:
                    raise BambuConnectionError("live connection broke")
    except (TimeoutError, aiohttp.ClientError) as err:
        # Never the error's own text: it carries the address with the token.
        raise BambuConnectionError(f"live connection failed ({type(err).__name__})") from err
