"""The live connection against a stand-in WebSocket."""

from __future__ import annotations

import asyncio

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.bambu_buddy.api import BambuAuthError, BambuClient, BambuConnectionError
from custom_components.bambu_buddy.api.live import listen

PINGS = web.AppKey("pings", list)
TOKENS = web.AppKey("tokens", list)


@pytest.fixture(autouse=True)
def _allow_local_sockets(socket_enabled):
    """The stand-in server listens on this machine."""


async def _serve(mode: str):
    async def token(_: web.Request) -> web.Response:
        return web.json_response({"token": "tok123"})

    async def socket(request: web.Request) -> web.WebSocketResponse:
        request.app[TOKENS].append(request.query.get("token"))
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        if mode == "refuse":
            await ws.close(code=4401)
            return ws
        await ws.send_json({"type": "printer_status", "printer_id": 1, "data": {"state": "RUNNING"}})
        await ws.send_str("not json")
        await ws.send_json({"type": "print_complete", "printer_id": 1, "data": {"status": "cancelled"}})
        if mode == "silent":
            async for message in ws:
                # Counts the pings, answers none.
                request.app[PINGS].append(message.json())
            return ws
        if mode == "ping":
            message = await ws.receive_json()
            request.app[PINGS].append(message)
            await ws.send_json({"type": "pong"})
            await ws.send_json({"type": "print_start", "printer_id": 2, "data": {}})
        await ws.close()
        return ws

    app = web.Application()
    app[PINGS] = []
    app[TOKENS] = []
    app.router.add_post("/api/v1/auth/ws-token", token)
    app.router.add_get("/api/v1/ws", socket)
    server = TestServer(app)
    await server.start_server()
    return server


async def _listen(server: TestServer, **kwargs) -> list[dict]:
    received: list[dict] = []
    async with aiohttp.ClientSession() as session:
        client = BambuClient(session, f"http://{server.host}:{server.port}", "bb_test")
        try:
            await listen(session, client, received.append, **kwargs)
        finally:
            await server.close()
    return received


async def test_messages_arrive_and_token_is_sent() -> None:
    server = await _serve("close")
    connected: list[bool] = []
    received = await _listen(server, on_connected=lambda: connected.append(True))
    assert [message["type"] for message in received] == ["printer_status", "print_complete"]
    assert received[1]["data"] == {"status": "cancelled"}
    assert server.app[TOKENS] == ["tok123"] and connected == [True]


async def test_refused_token() -> None:
    server = await _serve("refuse")
    with pytest.raises(BambuAuthError):
        await _listen(server)


async def test_asks_when_nothing_comes() -> None:
    """Bambuddy sends nothing while nothing changes: a ping keeps it honest,
    and its pong is not handed on."""
    server = await _serve("ping")
    received = await _listen(server, ping_interval=0.05)
    assert server.app[PINGS] == [{"type": "ping"}]
    assert [message["type"] for message in received] == ["printer_status", "print_complete", "print_start"]


async def test_dead_connection_is_noticed() -> None:
    server = await _serve("silent")
    with pytest.raises(BambuConnectionError, match="no answer"):
        await asyncio.wait_for(_listen(server, ping_interval=0.05), timeout=5)
    assert len(server.app[PINGS]) == 2


async def test_nobody_there() -> None:
    async with aiohttp.ClientSession() as session:
        client = BambuClient(session, "http://127.0.0.1:9", "bb_test", timeout=2)
        with pytest.raises(BambuConnectionError):
            await listen(session, client, lambda _: None)
