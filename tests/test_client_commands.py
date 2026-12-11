"""The commands reach Bambuddy as its API wants them."""

from __future__ import annotations

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from custom_components.bambu_buddy.api import BambuApiError, BambuClient

from .conftest import load

CALLS = web.AppKey("calls", list)
KEY = "bb_test_key"


@pytest.fixture(autouse=True)
def _allow_local_sockets(socket_enabled):
    """The stand-in server listens on this machine."""


@pytest.fixture
async def server():
    async def record(request: web.Request) -> web.StreamResponse:
        body = await request.json() if request.can_read_body else None
        request.app[CALLS].append(
            {
                "method": request.method,
                "path": request.path.removeprefix("/api/v1"),
                "query": dict(request.query),
                "body": body,
                "key": request.headers.get("X-API-Key"),
                "bearer": request.headers.get("Authorization"),
            }
        )
        path = request.path.removeprefix("/api/v1")
        answers = {
            "/maintenance/overview": load("maintenance.json"),
            "/firmware/updates": load("firmware.json"),
            "/queue/": load("queue.json") if request.method == "GET" else {"id": 5, "status": "pending"},
            "/archives/stats": load("statistics.json"),
            "/updates/check": load("update_check.json"),
            "/cloud/status": load("cloud_status.json"),
            "/makerworld/status": load("makerworld_status.json"),
            "/auth/login": {"access_token": "jwt", "requires_2fa": False},
            "/auth/2fa/verify": {"access_token": "jwt2", "user": {}},
            "/auth/me": load("auth_me.json"),
            "/api-keys/": {"id": 3, "key": "bb_new_key"},
        }
        if path.endswith("/cover"):
            if "/2/" in path:
                return web.json_response({"detail": "No cover"}, status=404)
            return web.Response(body=b"\x89PNG", content_type="image/png")
        if path.endswith("/camera/snapshot"):
            return web.Response(body=b"\xff\xd8", content_type="image/jpeg")
        return web.json_response(answers.get(path, {"success": True}))

    app = web.Application()
    app[CALLS] = []
    app.router.add_route("*", "/{tail:.*}", record)
    test_server = TestServer(app)
    await test_server.start_server()
    yield test_server
    await test_server.close()


@pytest.fixture
async def client(server):
    async with aiohttp.ClientSession() as session:
        yield BambuClient(session, f"http://{server.host}:{server.port}", KEY)


def sent(server) -> list[tuple]:
    return [(c["method"], c["path"], c["query"], c["body"]) for c in server.app[CALLS]]


async def test_printer_commands(client, server) -> None:
    await client.set_speed(1, 3)
    await client.set_nozzle_temperature(1, 250, 1)
    await client.set_bed_temperature(1, 60)
    await client.set_chamber_temperature(1, 45)
    await client.set_fan(1, "aux", 70)
    await client.set_airduct_mode(1, "heating")
    await client.select_extruder(1, 0)
    await client.set_print_option(1, "clump_detector", False)
    await client.set_ams_backup(1, True)
    await client.clear_hms(1)
    assert sent(server) == [
        ("POST", "/printers/1/print-speed", {"mode": "3"}, None),
        ("POST", "/printers/1/temperature/nozzle", {"target": "250", "nozzle": "1"}, None),
        ("POST", "/printers/1/temperature/bed", {"target": "60"}, None),
        ("POST", "/printers/1/temperature/chamber", {"target": "45"}, None),
        ("POST", "/printers/1/fan-speed", {"fan": "aux", "speed": "70"}, None),
        ("POST", "/printers/1/airduct-mode", {"mode": "heating"}, None),
        ("POST", "/printers/1/select-extruder", {"extruder": "0"}, None),
        ("POST", "/printers/1/print-options", {"module_name": "clump_detector", "enabled": "false"}, None),
        ("POST", "/printers/1/ams-backup", {"enabled": "true"}, None),
        ("POST", "/printers/1/hms/clear", {}, None),
    ]
    assert all(call["key"] == KEY for call in server.app[CALLS])


async def test_filament_and_motion(client, server) -> None:
    await client.load_filament(1, 6)
    await client.load_filament(1, 255, 0)
    await client.unload_filament(1)
    await client.refresh_slot(1, 129, 0)
    await client.start_drying(1, 128, 65, 8, "PETG", True)
    await client.start_drying(1, 0, 55, 4)
    await client.stop_drying(1, 128)
    await client.skip_objects(2, [390, 391])
    await client.home_axes(2, "xy")
    await client.move_xy(2, x=10)
    await client.move_bed(2, -5)
    await client.extrude(2, 20)
    assert sent(server) == [
        ("POST", "/printers/1/ams/load", {"tray_id": "6"}, None),
        ("POST", "/printers/1/ams/load", {"tray_id": "255", "extruder_id": "0"}, None),
        ("POST", "/printers/1/ams/unload", {}, None),
        ("POST", "/printers/1/ams/129/slot/0/refresh", {}, None),
        (
            "POST",
            "/printers/1/drying/start",
            {"ams_id": "128", "temp": "65", "duration": "8", "filament": "PETG", "rotate_tray": "true"},
            None,
        ),
        (
            "POST",
            "/printers/1/drying/start",
            {"ams_id": "0", "temp": "55", "duration": "4", "rotate_tray": "false"},
            None,
        ),
        ("POST", "/printers/1/drying/stop", {"ams_id": "128"}, None),
        ("POST", "/printers/2/print/skip-objects", {}, [390, 391]),
        ("POST", "/printers/2/home-axes", {"axes": "xy"}, None),
        ("POST", "/printers/2/xy-jog", {"x": "10", "y": "0"}, None),
        ("POST", "/printers/2/bed-jog", {"distance": "-5"}, None),
        ("POST", "/printers/2/extruder-jog", {"distance": "20"}, None),
    ]


async def test_server_parts(client, server) -> None:
    maintenance = await client.maintenance()
    assert sorted(maintenance) == [1, 2, 3] and maintenance[1].print_hours > 40
    assert maintenance[1].tasks and maintenance[1].state in ("ok", "due_soon", "overdue")
    firmware = await client.firmware()
    assert firmware[1].current == "01.03.00.00" and not firmware[1].update_available
    queue = await client.queue()
    assert [item.status for item in queue] == ["pending", "pending", "completed"] and queue[0].name
    stats = await client.statistics()
    assert (stats.total_prints, stats.cancelled_prints) == (65, 3)
    update = await client.server_update()
    assert update.current == "1.3.2" and update.release_url.startswith("https://github.com/")
    cloud = await client.cloud_status()
    assert cloud.connected and not cloud.expired and cloud.can_download
    await client.perform_maintenance(4, "erledigt")
    item = await client.queue_add(printer_id=1, library_file_id=44, plate_id=None)
    assert item.id == 5
    await client.queue_start(5)
    await client.queue_cancel(5)
    assert sent(server)[-4:] == [
        ("POST", "/maintenance/items/4/perform", {}, {"notes": "erledigt"}),
        ("POST", "/queue/", {}, {"printer_id": 1, "library_file_id": 44}),
        ("POST", "/queue/5/start", {}, None),
        ("POST", "/queue/5/cancel", {}, None),
    ]


async def test_pictures(client, server) -> None:
    assert await client.cover(1) == (b"\x89PNG", "image/png")
    assert await client.cover(2) is None
    assert await client.camera_snapshot(1, "tok") == b"\xff\xd8"
    snapshot = server.app[CALLS][-1]
    # The camera takes the token in the address and no key.
    assert snapshot["query"] == {"token": "tok"} and snapshot["key"] is None
    assert client.camera_stream_url(1, "tok", 5).endswith("/api/v1/printers/1/camera/stream?fps=5&token=tok")


async def test_signing_in_uses_the_session_not_the_key(server) -> None:
    async with aiohttp.ClientSession() as session:
        nobody = BambuClient(session, f"http://{server.host}:{server.port}")
        answer = await nobody.login("andi", "geheim")
        assert answer["access_token"] == "jwt"
        assert await nobody.verify_2fa("pre", "123456", "totp") == "jwt2"
        person = await nobody.session_permissions("jwt")
        assert "printers:read" in person.permissions
        key = await nobody.create_api_key("jwt", "Home Assistant", can_read_status=True, can_control_printer=True)
        assert key == "bb_new_key"
    calls = server.app[CALLS]
    assert calls[0]["body"] == {"username": "andi", "password": "geheim"} and calls[0]["bearer"] is None
    assert calls[1]["body"] == {"pre_auth_token": "pre", "code": "123456", "method": "totp"}
    assert calls[2]["bearer"] == "Bearer jwt" and calls[2]["key"] is None
    assert calls[3]["bearer"] == "Bearer jwt"
    assert calls[3]["body"] == {"name": "Home Assistant", "can_read_status": True, "can_control_printer": True}


async def test_bambu_account(client, server) -> None:
    await client.cloud_login("a@example.com", "geheim", "global")
    await client.cloud_verify("a@example.com", "654321", "tfa")
    await client.makerworld_resolve("https://makerworld.com/models/1")
    await client.makerworld_import(4711, 12)
    assert [(c["path"], c["body"]) for c in server.app[CALLS]] == [
        ("/cloud/login", {"email": "a@example.com", "password": "geheim", "region": "global"}),
        ("/cloud/verify", {"email": "a@example.com", "code": "654321", "tfa_key": "tfa", "region": "global"}),
        ("/makerworld/resolve", {"url": "https://makerworld.com/models/1"}),
        ("/makerworld/import", {"model_id": 4711, "profile_id": 12}),
    ]


async def test_key_missing_in_the_answer(server) -> None:
    async with aiohttp.ClientSession() as session:
        client = BambuClient(session, f"http://{server.host}:{server.port}", KEY)
        with pytest.raises(BambuApiError, match="no token"):
            # This path answers {"success": true}: no token in it.
            await client.websocket_token()
