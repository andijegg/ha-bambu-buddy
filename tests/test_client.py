"""The client against a stand-in Bambuddy that serves the recorded answers."""

from __future__ import annotations

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.bambu_buddy.api import (
    BambuApiError,
    BambuAuthError,
    BambuClient,
    BambuConnectionError,
    BambuNotFoundError,
    BambuPermissionError,
    normalize_url,
)

from .conftest import load

KEY = "bb_test_key"
CALLS = web.AppKey("calls", list)


def _needs_key(handler):
    async def wrapped(request: web.Request) -> web.StreamResponse:
        request.app[CALLS].append((request.method, request.path, dict(request.query)))
        if request.headers.get("X-API-Key") != KEY:
            return web.json_response({"detail": "Invalid API key"}, status=401)
        return await handler(request)

    return wrapped


def _json(name: str):
    async def handler(_: web.Request) -> web.Response:
        return web.json_response(load(name))

    return _needs_key(handler)


async def _status(request: web.Request) -> web.Response:
    names = {"1": "status_h2c_failed.json", "2": "status_p1s_finish.json", "3": "status_a1mini_idle.json"}
    name = names.get(request.match_info["id"])
    if name is None:
        return web.json_response({"detail": "Printer not found"}, status=404)
    return web.json_response(load(name))


async def _print_log(request: web.Request) -> web.Response:
    # As the real one: an unknown sort column is refused.
    if request.query.get("sort_by") != "date" or request.query.get("sort_dir") != "desc":
        return web.json_response({"detail": "Cannot sort"}, status=400)
    names = {"1": "print_log_h2c.json", "2": "print_log_p1s.json", "3": "print_log_a1mini.json"}
    return web.json_response(load(names[request.query["printer_id"]]))


async def _ok(_: web.Request) -> web.Response:
    return web.json_response({"success": True})


async def _open(request: web.Request) -> web.Response:
    request.app[CALLS].append((request.method, request.path, dict(request.query)))
    answers = {
        "/health": {"status": "healthy"},
        "/api/v1/updates/version": load("version.json"),
        "/api/v1/auth/status": load("auth_status.json"),
    }
    return web.json_response(answers[request.path])


@pytest.fixture(autouse=True)
def _allow_local_sockets(socket_enabled):
    """The stand-in server listens on this machine; Home Assistant's test
    plugin blocks sockets unless a test asks for them."""


@pytest.fixture
async def server():
    app = web.Application()
    app[CALLS] = []
    for path in ("/health", "/api/v1/updates/version", "/api/v1/auth/status"):
        app.router.add_get(path, _open)
    app.router.add_get("/api/v1/auth/me", _json("auth_me.json"))
    app.router.add_get("/api/v1/printers/", _json("printers.json"))
    app.router.add_get("/api/v1/bulk/printer-statuses", _json("bulk_statuses.json"))
    app.router.add_get("/api/v1/printers/{id}/status", _needs_key(_status))
    app.router.add_get("/api/v1/print-log/", _needs_key(_print_log))
    for action in ("print/pause", "print/resume", "print/stop", "chamber-light", "clear-plate", "refresh-status"):
        app.router.add_post("/api/v1/printers/{id}/" + action, _needs_key(_ok))

    async def token(_: web.Request) -> web.Response:
        return web.json_response({"token": "tok123", "expires_in": 3600})

    async def forbidden(_: web.Request) -> web.Response:
        return web.json_response({"detail": "API keys cannot be used for administrative operations"}, status=403)

    async def broken(_: web.Request) -> web.Response:
        return web.Response(text="<html>Bad Gateway</html>", status=502, content_type="text/html")

    async def not_json(_: web.Request) -> web.Response:
        return web.Response(text="<html>login</html>", content_type="text/html")

    async def empty_token(_: web.Request) -> web.Response:
        return web.json_response({})

    app.router.add_post("/api/v1/auth/ws-token", _needs_key(token))
    app.router.add_post("/api/v1/printers/camera/stream-token", _needs_key(empty_token))
    app.router.add_get("/api/v1/printers/7/status", _needs_key(forbidden))
    app.router.add_get("/api/v1/printers/8/status", _needs_key(broken))
    app.router.add_get("/api/v1/printers/9/status", _needs_key(not_json))
    test_server = TestServer(app)
    await test_server.start_server()
    yield test_server
    await test_server.close()


@pytest.fixture
async def client(server):
    async with aiohttp.ClientSession() as session:
        yield BambuClient(session, f"http://{server.host}:{server.port}", KEY)


async def test_open_endpoints_need_no_key(server) -> None:
    async with aiohttp.ClientSession() as session:
        nobody = BambuClient(session, f"{server.host}:{server.port}")
        assert await nobody.health() is True
        assert await nobody.version() == "1.3.2"
        assert await nobody.auth_enabled() is True


async def test_reading(client) -> None:
    printers = await client.printers()
    assert [p.model for p in printers] == ["H2C", "P1S", "A1 Mini"]
    assert (await client.status(1)).gcode_state == "FAILED"
    assert sorted(await client.statuses([1, 2, 3])) == [1, 2, 3]
    assert (await client.key_info()).username == "tester"
    last = await client.last_print(1)
    assert last.status == "cancelled" and last.failure_reason == "userCancelled"
    assert await client.last_print(3) is None
    assert await client.websocket_token() == "tok123"


async def test_control(client, server) -> None:
    await client.pause(1)
    await client.resume(1)
    await client.stop(1)
    await client.set_chamber_light(2, True)
    await client.set_chamber_light(2, False)
    await client.clear_plate(1)
    calls = server.app[CALLS]
    assert [path for _, path, _ in calls] == [
        "/api/v1/printers/1/print/pause",
        "/api/v1/printers/1/print/resume",
        "/api/v1/printers/1/print/stop",
        "/api/v1/printers/2/chamber-light",
        "/api/v1/printers/2/chamber-light",
        "/api/v1/printers/1/clear-plate",
    ]
    assert all(method == "POST" for method, _, _ in calls)
    assert [query for _, _, query in calls[3:5]] == [{"on": "true"}, {"on": "false"}]


async def test_errors(client, server) -> None:
    with pytest.raises(BambuNotFoundError):
        await client.status(4)
    with pytest.raises(BambuPermissionError, match="administrative"):
        await client.status(7)
    with pytest.raises(BambuApiError) as broken:
        await client.status(8)
    assert broken.value.status == 502
    with pytest.raises(BambuApiError, match="not JSON"):
        await client.status(9)
    with pytest.raises(BambuApiError, match="no token"):
        await client.camera_token()
    async with aiohttp.ClientSession() as session:
        wrong = BambuClient(session, f"http://{server.host}:{server.port}", "bb_wrong")
        with pytest.raises(BambuAuthError):
            await wrong.printers()


async def test_no_answer() -> None:
    async with aiohttp.ClientSession() as session:
        nowhere = BambuClient(session, "http://127.0.0.1:9", KEY, timeout=2)
        with pytest.raises(BambuConnectionError) as error:
            await nowhere.printers()
        # The message names the kind of failure, never the address or key.
        assert "127.0.0.1" not in str(error.value) and KEY not in str(error.value)


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("192.168.1.50:8050", "http://192.168.1.50:8050"),
        (" http://192.168.1.50:8050/ ", "http://192.168.1.50:8050"),
        ("https://bambuddy.example.com/api/v1", "https://bambuddy.example.com"),
        ("https://example.com/bambuddy/", "https://example.com/bambuddy"),
        ("homeassistant.local:8000", "http://homeassistant.local:8000"),
    ],
)
def test_normalize_url(typed, expected) -> None:
    assert normalize_url(typed) == expected


@pytest.mark.parametrize("typed", ["", "   ", "ftp://host", "http://"])
def test_normalize_url_refuses(typed) -> None:
    with pytest.raises(ValueError):
        normalize_url(typed)
