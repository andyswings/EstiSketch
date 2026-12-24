"""Headless unit and integration tests for EstiSketch's local MCP endpoint."""

from __future__ import annotations

import io
import json
import os
from pathlib import Path
import subprocess
import sys
import urllib.error
import urllib.request

import pytest

from typing import Any

from EstiSketch import config
from EstiSketch.mcp import (
    DEFAULT_PROTOCOL_VERSION,
    MAX_BODY_BYTES,
    HeadlessCanvas,
    LocalMcpHttpServer,
    McpServer,
    McpSession,
    build_client_config_snippet,
    build_mcp_server,
    generate_auth_token,
    run_stdio_server,
    run_stdio_to_http_bridge,
)
from EstiSketch.mcp.tools import to_inches

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def _rpc_call(
    server: McpServer,
    method: str,
    params: dict[str, object] | None = None,
    req_id: int = 1,
) -> dict[str, Any]:
    """Send a JSON-RPC request directly through ``McpServer``."""
    payload: dict[str, object] = {
        "jsonrpc": "2.0",
        "id": req_id,
        "method": method,
    }
    if params is not None:
        payload["params"] = params
    response = server.handle_payload(payload)
    assert isinstance(response, dict)
    return response


def _tool_call(
    server: McpServer,
    name: str,
    arguments: dict[str, object] | None = None,
    req_id: int = 1,
) -> dict[str, Any]:
    """Invoke a tool on ``McpServer`` and return its decoded ``structuredContent``."""
    resp = _rpc_call(
        server,
        "tools/call",
        {"name": name, "arguments": arguments or {}},
        req_id=req_id,
    )
    assert "result" in resp, resp
    result = resp["result"]
    assert isinstance(result, dict)
    assert result.get("isError") is False, result
    structured = result.get("structuredContent")
    assert isinstance(structured, dict)
    return structured


def test_mcp_package_imports_headlessly_without_gi_or_cairo() -> None:
    """Importing EstiSketch.mcp in a fresh subprocess must not pull in GTK or Cairo."""
    env = dict(os.environ)
    env["PYTHONPATH"] = str(SRC_DIR)
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            (
                "import sys; import EstiSketch.mcp; "
                "assert 'gi' not in sys.modules and 'cairo' not in sys.modules"
            ),
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_protocol_handshake_batch_resources_and_read_only_guard() -> None:
    """Verify MCP handshake, notification rules, bool-id rejection, batch, and read-only."""
    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    server = build_mcp_server(session, read_only=False)

    init_resp = _rpc_call(
        server,
        "initialize",
        {"protocolVersion": "2024-11-05", "clientInfo": {"name": "pytest"}},
    )
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"
    server.initialized = False

    # Notifications must return None; only notifications/initialized marks initialized.
    assert (
        server.handle_payload({"jsonrpc": "2.0", "method": "notifications/cancelled"})
        is None
    )
    assert server.initialized is False
    assert (
        server.handle_payload({"jsonrpc": "2.0", "method": "notifications/initialized"})
        is None
    )
    assert server.initialized is True

    # Unknown protocol version falls back to DEFAULT_PROTOCOL_VERSION.
    fallback_init = _rpc_call(server, "initialize", {"protocolVersion": "1999-01-01"})
    assert fallback_init["result"]["protocolVersion"] == DEFAULT_PROTOCOL_VERSION

    # Reject bool as JSON-RPC id.
    bool_resp = server.handle_payload({"jsonrpc": "2.0", "id": True, "method": "ping"})
    assert isinstance(bool_resp, dict)
    assert "error" in bool_resp

    # Parse error on malformed JSON.
    parse_err = json.loads(server.handle_json_text("{bad json") or "{}")
    assert parse_err["error"]["code"] == -32700

    # Batch request support.
    batch = server.handle_payload(
        [
            {"jsonrpc": "2.0", "id": 10, "method": "ping"},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 11, "method": "unknown/method"},
        ]
    )
    assert isinstance(batch, list) and len(batch) == 2
    assert isinstance(batch[0], dict) and batch[0]["result"] == {}
    assert isinstance(batch[1], dict) and isinstance(batch[1]["error"], dict)
    assert batch[1]["error"]["code"] == -32601

    # Tools & resources discovery + reading.
    tools_resp = _rpc_call(server, "tools/list")
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert "create_rectangular_room" in tool_names
    assert "get_project_summary" in tool_names

    resources_resp = _rpc_call(server, "resources/list")
    uris = {r["uri"] for r in resources_resp["result"]["resources"]}
    assert "estisketch://project/summary" in uris
    assert "estisketch://catalog/fixtures" in uris

    read_res = _rpc_call(
        server,
        "resources/read",
        {"uri": "estisketch://project/summary"},
    )
    summary_data = json.loads(read_res["result"]["contents"][0]["text"])
    assert "totals" in summary_data

    # Read-only server blocks mutating tools but allows queries.
    ro_server = build_mcp_server(session, read_only=True)
    info = _tool_call(ro_server, "get_project_info")
    assert "counts" in info
    blocked = _rpc_call(
        ro_server,
        "tools/call",
        {
            "name": "add_wall",
            "arguments": {"start": [0, 0], "end": [120, 0]},
        },
    )
    assert blocked["result"]["isError"] is True
    assert "read-only" in blocked["result"]["content"][0]["text"]


def test_to_inches_unit_conversions_and_measurement_strings() -> None:
    """Ensure bare scalars, unit overrides, and imperial/metric strings convert cleanly."""
    assert to_inches(24) == pytest.approx(24.0)
    assert to_inches(10, unit="ft") == pytest.approx(120.0)
    assert to_inches(1, unit="m") == pytest.approx(39.37007874, rel=1e-6)
    assert to_inches(100, unit="cm") == pytest.approx(39.37007874, rel=1e-6)
    assert to_inches(3000, unit="mm") == pytest.approx(118.1102362, rel=1e-6)
    assert to_inches("12' 6\"") == pytest.approx(150.0)
    assert to_inches("3.5 m") == pytest.approx(137.7952756, rel=1e-6)
    assert to_inches("3000 mm") == pytest.approx(118.1102362, rel=1e-6)
    assert to_inches("10 ft") == pytest.approx(120.0)
    assert to_inches("36 in") == pytest.approx(36.0)


def test_end_to_end_drafting_framing_openings_updates_and_undo_redo(tmp_path: Path) -> None:
    """Exercise creating a house plan, framing, roof, layout checks, undo, and persistence."""
    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    server = build_mcp_server(session, read_only=False)

    # Create a 20' x 16' rectangular room.
    rect = _tool_call(
        server,
        "create_rectangular_room",
        {
            "origin": [0, 0],
            "width": 20,
            "depth": 16,
            "unit": "ft",
            "name": "Living Room",
            "room_number": "101",
            "room_type": "living",
        },
    )
    room_id = rect["room"]["identifier"]
    wall_ids = [w["identifier"] for w in rect["walls"]]
    assert len(wall_ids) == 4
    assert rect["walls"][0]["length_in"] == pytest.approx(240.0)

    # Place door & window (checking Window width/height/sill_height behavior).
    door = _tool_call(
        server,
        "add_door",
        {"wall_id": wall_ids[0], "position_ratio": 0.5, "width": "3 ft", "height": "80 in"},
    )
    assert door["width_in"] == pytest.approx(36.0)
    window = _tool_call(
        server,
        "add_window",
        {
            "wall_id": wall_ids[1],
            "position_ratio": 0.4,
            "width": 48.0,
            "height": 60.0,
            "sill_height": 30.0,
            "window_type": "casement",
        },
    )
    assert window["width_in"] == pytest.approx(48.0)
    assert window["height_in"] == pytest.approx(60.0)
    assert window["sill_height_in"] == pytest.approx(30.0)
    assert window["window_type"] == "casement"

    # Interior partition wall + wall batch + additional room.
    partition = _tool_call(
        server,
        "add_wall",
        {"start": [120, 0], "end": [120, 192], "exterior_wall": False},
    )
    batch_walls = _tool_call(
        server,
        "add_walls",
        {
            "walls": [
                {"start": [240, 0], "end": [360, 0]},
                {"start": [360, 0], "end": [360, 192]},
            ]
        },
    )
    assert batch_walls["count"] == 2
    _tool_call(
        server,
        "add_room",
        {
            "points": [[0, 0], [120, 0], [120, 192], [0, 192]],
            "name": "Study",
            "floor_finish": "hardwood",
        },
    )

    # Fixtures, cabinetry, structural members, stair, floor opening, annotations.
    catalog = _tool_call(server, "list_catalog_fixtures", {"query": "toilet"})
    assert catalog["count"] >= 1
    fx = _tool_call(
        server,
        "add_fixture",
        {"symbol_type": "toilet", "position": [60, 60], "rotation_deg": 90.0},
    )
    assert fx["rotation_deg"] == pytest.approx(90.0)
    kitchen = _tool_call(
        server,
        "add_kitchen_or_vanity_layout",
        {"layout_type": "l_kitchen", "origin": [12, 12], "run_a": 108, "run_b": 84},
    )
    assert kitchen["count"] > 0

    col = _tool_call(server, "add_column", {"position": [120, 96], "width": 6, "height": 96})
    assert col["width_in"] == pytest.approx(6.0)
    beam = _tool_call(server, "add_beam", {"start": [0, 96], "end": [240, 96]})
    assert beam["span_length" if "span_length" in beam else "start_in"] is not None
    rail = _tool_call(server, "add_railing", {"start": [0, 200], "end": [120, 200]})
    assert rail["height_in"] == pytest.approx(36.0)
    stair = _tool_call(server, "add_stair", {"start_point": [150, 40], "num_steps": 14})
    assert stair["num_steps"] == 14
    opening = _tool_call(
        server,
        "add_floor_opening",
        {"points": [[150, 40], [186, 40], [186, 120], [150, 120]], "label": "STAIR WELL"},
    )
    assert opening["label"] == "STAIR WELL"
    txt = _tool_call(server, "add_text", {"position": [40, 40], "content": "Note A"})
    assert txt["content"] == "Note A"
    dim = _tool_call(server, "add_dimension", {"start": [0, 0], "end": [240, 0], "offset": 18})
    assert dim["offset_in"] == pytest.approx(18.0)

    # Update & query model.
    updated_room = _tool_call(
        server,
        "update_object",
        {"identifier": room_id, "properties": {"name": "Great Room"}},
    )
    assert updated_room["name"] == "Great Room"
    queried = _tool_call(server, "query_model", {"query": "great room"})
    assert any(item["identifier"] == room_id for item in queried["matches"])

    # Summary & layout checks.
    summary = _tool_call(server, "get_project_summary")
    assert summary["totals"]["door_count"] == 1
    assert summary["totals"]["window_count"] == 1
    checks = _tool_call(server, "run_layout_checks")
    assert "issue_count" in checks

    # Generate roof from outer 4 rectangular walls (2 eaves + 2 gables).
    roof = _tool_call(
        server,
        "generate_roof",
        {
            "eave_wall_ids": [wall_ids[0], wall_ids[2]],
            "gable_wall_ids": [wall_ids[1], wall_ids[3]],
            "pitch_rise": 6,
            "pitch_run": 12,
            "overhang": 12.0,
        },
    )
    assert roof["object_type"] == "roof"
    assert roof["pitch_rise"] == pytest.approx(6.0)

    # Wall cleanup dry_run & apply.
    cleanup_report = _tool_call(server, "cleanup_walls", {"dry_run": True})
    assert cleanup_report["dry_run"] is True

    # Delete a wall and confirm hosted openings cascade-remove cleanly.
    deleted = _tool_call(server, "delete_object", {"identifier": wall_ids[0]})
    assert deleted["deleted"] is True
    assert door["identifier"] in deleted["cascade_removed_openings"]

    # Undo restores the deleted wall & door; redo deletes them again.
    undo_res = _tool_call(server, "undo")
    assert undo_res["undone"] is True
    assert _tool_call(server, "get_object", {"identifier": wall_ids[0]})["identifier"] == wall_ids[0]
    redo_res = _tool_call(server, "redo")
    assert redo_res["redone"] is True

    # Delete partition wall as well.
    _tool_call(server, "delete_object", {"identifier": partition["identifier"]})

    # Building units lifecycle.
    u_a = _tool_call(server, "manage_building_units", {"action": "add", "name": "Unit A"})
    assign_res = _tool_call(
        server,
        "manage_building_units",
        {"action": "assign", "unit_id": u_a["id"], "object_ids": [room_id, wall_ids[1]]},
    )
    assert assign_res["assigned_count"] == 2
    u_b = _tool_call(
        server,
        "manage_building_units",
        {
            "action": "duplicate_mirrored",
            "source_unit_id": u_a["id"],
            "axis": "x",
            "coord": 300.0,
            "name": "Unit B",
        },
    )
    assert u_b["cloned_count"] >= 2
    unit_list = _tool_call(server, "manage_building_units", {"action": "list"})
    assert len(unit_list["units"]) == 2
    assert "floor_area_sqft" in unit_list["summaries"][0]
    _tool_call(server, "manage_building_units", {"action": "sync_linked", "source_unit_id": u_a["id"]})
    _tool_call(server, "manage_building_units", {"action": "remove", "unit_id": u_b["id"]})

    # Save -> reset -> reopen round-trip.
    project_file = tmp_path / "mcp_roundtrip.esk"
    saved = _tool_call(server, "save_project", {"filepath": str(project_file)})
    assert saved["saved"] is True
    assert project_file.exists()

    _tool_call(server, "new_project")
    empty_info = _tool_call(server, "get_project_info")
    assert empty_info["counts"]["rooms"] == 0

    _tool_call(server, "open_project", {"filepath": str(project_file)})
    reopened_info = _tool_call(server, "get_project_info")
    assert reopened_info["counts"]["rooms"] >= 1


def test_levels_layers_unit_system_and_lock_guards() -> None:
    """Verify levels, layers, unit switching, and locked layer/object protection."""
    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    server = build_mcp_server(session, read_only=False)

    lvl2 = _tool_call(server, "add_level", {"name": "Second Floor", "elevation": "9 ft"})
    assert lvl2["elevation_in"] == pytest.approx(108.0)

    lay = _tool_call(server, "add_layer", {"name": "Framing", "level_id": lvl2["id"]})
    wall = _tool_call(
        server,
        "add_wall",
        {"start": [0, 0], "end": [120, 0], "layer_id": lay["id"]},
    )

    # Lock layer -> subsequent wall addition on that layer is rejected.
    _tool_call(server, "set_layer_properties", {"layer_id": lay["id"], "locked": True})
    locked_add = _rpc_call(
        server,
        "tools/call",
        {
            "name": "add_wall",
            "arguments": {"start": [0, 24], "end": [120, 24], "layer_id": lay["id"]},
        },
    )
    assert locked_add["result"]["isError"] is True
    assert "locked" in locked_add["result"]["content"][0]["text"].lower()

    # Unlock layer, lock object directly -> update_object rejected.
    _tool_call(server, "set_layer_properties", {"layer_id": lay["id"], "locked": False})
    _tool_call(
        server,
        "update_object",
        {"identifier": wall["identifier"], "properties": {"locked": True}},
    )
    locked_edit = _rpc_call(
        server,
        "tools/call",
        {
            "name": "update_object",
            "arguments": {
                "identifier": wall["identifier"],
                "properties": {"height": 120.0},
            },
        },
    )
    assert locked_edit["result"]["isError"] is True

    # Unit system switch.
    unit_res = _tool_call(server, "set_unit_system", {"unit_system": "millimeters"})
    assert unit_res["unit_system"] == "millimeters"


def test_stdio_transport_keeps_stdout_clean_even_during_undo() -> None:
    """Verify stdio transport emits strictly one valid JSON-RPC line per request."""
    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    server = build_mcp_server(session, read_only=False)

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {
                "name": "create_rectangular_room",
                "arguments": {"width": 120, "depth": 120},
            },
        },
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "undo", "arguments": {}},
        },
    ]
    in_buf = io.StringIO("\n".join(json.dumps(r) for r in requests) + "\n")
    out_buf = io.StringIO()
    run_stdio_server(server, stdin=in_buf, stdout=out_buf)

    lines = [ln for ln in out_buf.getvalue().splitlines() if ln.strip()]
    assert len(lines) == 3  # Notification produced no output line
    parsed_ids = [json.loads(ln)["id"] for ln in lines]
    assert parsed_ids == [1, 2, 3]


def _post_http(
    url: str,
    body: bytes,
    headers: dict[str, str] | None = None,
) -> tuple[int, dict[str, str], str]:
    """Perform an HTTP POST and return ``(status, headers, text)`` even on 4xx."""
    req = urllib.request.Request(
        url,
        data=body,
        headers=headers or {"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=5.0) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8")


def test_http_server_security_status_codes_and_stdio_bridge() -> None:
    """Test loopback bind enforcement, Origin check, Bearer auth, 413/405/404, and bridge."""
    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    server = build_mcp_server(session, read_only=False)

    with pytest.raises(ValueError):
        LocalMcpHttpServer(server, host="0.0.0.0", port=0)

    token = generate_auth_token()
    http_srv = LocalMcpHttpServer(server, host="127.0.0.1", port=0, auth_token=token)
    http_srv.start()
    try:
        url = http_srv.endpoint_url
        ping_bytes = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode("utf-8")

        # 403 on untrusted Origin.
        status, _, _ = _post_http(
            url,
            ping_bytes,
            headers={
                "Content-Type": "application/json",
                "Origin": "https://evil.example",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 403

        # 401 when Bearer token is missing or wrong.
        status, _, _ = _post_http(url, ping_bytes)
        assert status == 401
        status, _, _ = _post_http(
            url,
            ping_bytes,
            headers={"Content-Type": "application/json", "Authorization": "Bearer wrong"},
        )
        assert status == 401

        # 200 with valid localhost Origin and Bearer token.
        status, _, text = _post_http(
            url,
            ping_bytes,
            headers={
                "Content-Type": "application/json",
                "Origin": "http://localhost:3000",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 200
        assert json.loads(text)["result"] == {}

        # 202 for notification.
        notif_bytes = json.dumps(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        ).encode("utf-8")
        status, _, text = _post_http(
            url,
            notif_bytes,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        assert status == 202
        assert text == ""

        # 405 on GET /mcp.
        get_req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {token}"},
            method="GET",
        )
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            urllib.request.urlopen(get_req, timeout=5.0)
        assert exc_info.value.code == 405

        # 404 on wrong path.
        bad_path_url = f"http://127.0.0.1:{http_srv.port}/other"
        status, _, _ = _post_http(
            bad_path_url,
            ping_bytes,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
        )
        assert status == 404

        # 413 when declared Content-Length exceeds MAX_BODY_BYTES.
        status, _, _ = _post_http(
            url,
            b"{}",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {token}",
                "Content-Length": str(MAX_BODY_BYTES + 1),
            },
        )
        assert status == 413

        # stdio-to-HTTP bridge end-to-end test.
        bridge_line = json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 99,
                "method": "tools/call",
                "params": {"name": "get_project_info", "arguments": {}},
            }
        )
        bridge_in = io.StringIO(f"{bridge_line}\n")
        bridge_out = io.StringIO()
        run_stdio_to_http_bridge(url, auth_token=token, stdin=bridge_in, stdout=bridge_out)
        bridge_resp = json.loads(bridge_out.getvalue().strip())
        assert bridge_resp["id"] == 99
        assert bridge_resp["result"]["isError"] is False
    finally:
        http_srv.stop()


def test_default_settings_and_snippet_generation() -> None:
    """Ensure MCP defaults are opt-in/disabled and client config snippet is valid JSON."""
    assert config.DEFAULT_SETTINGS["MCP_ENABLED"] is False
    assert config.DEFAULT_SETTINGS["MCP_PORT"] == 8765
    assert config.DEFAULT_SETTINGS["MCP_READ_ONLY"] is False
    assert config.DEFAULT_SETTINGS["MCP_AUTH_TOKEN"] == ""

    snippet_raw = build_client_config_snippet(8765, auth_token="secret", project_path="/tmp/a.esk")
    parsed = json.loads(snippet_raw)
    assert parsed["mcpServers"]["estisketch-live"]["url"] == "http://127.0.0.1:8765/mcp"
    assert (
        parsed["mcpServers"]["estisketch-live"]["headers"]["Authorization"] == "Bearer secret"
    )
    assert "/tmp/a.esk" in parsed["mcpServers"]["estisketch-headless"]["args"]


def test_plugin_mcp_provider_hook_ordering_read_only_and_isolation() -> None:
    """Verify PluginContext MCP provider sorting, isolation, and read-only enforcement."""
    from EstiSketch.mcp.protocol import McpToolSpec
    from EstiSketch.plugins import McpProviderSpec, PluginContext

    ctx = PluginContext()
    order_log: list[str] = []

    def _low_register(server: object, _session: object) -> None:
        order_log.append("low")
        assert isinstance(server, McpServer)
        server.register_tool(
            McpToolSpec(
                name="plugin_mutating_tool",
                description="Mutating plugin tool.",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {"mutated": True},
                mutating=True,
                read_only_hint=False,
            )
        )

    def _high_register(server: object, _session: object) -> None:
        order_log.append("high")
        assert isinstance(server, McpServer)
        server.register_tool(
            McpToolSpec(
                name="plugin_read_tool",
                description="Read-only plugin tool.",
                input_schema={"type": "object", "properties": {}},
                handler=lambda _a: {"ok": True},
                mutating=False,
                read_only_hint=True,
            )
        )

    def _broken_register(_server: object, _session: object) -> None:
        raise RuntimeError("boom")

    ctx.register_mcp_provider(
        McpProviderSpec(provider_id="z_low", register_mcp=_low_register, priority=10)
    )
    ctx.register_mcp_provider(
        McpProviderSpec(provider_id="a_high", register_mcp=_high_register, priority=100)
    )
    ctx.register_mcp_provider(
        McpProviderSpec(provider_id="broken", register_mcp=_broken_register, priority=50)
    )

    sorted_ids = [spec.provider_id for spec in ctx.sorted_mcp_providers()]
    assert sorted_ids == ["a_high", "broken", "z_low"]

    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    with pytest.warns(UserWarning, match="broken"):
        server = build_mcp_server(
            session,
            read_only=True,
            mcp_providers=ctx.sorted_mcp_providers(),
        )

    assert order_log == ["high", "low"]
    assert _tool_call(server, "plugin_read_tool") == {"ok": True}

    blocked = _rpc_call(
        server,
        "tools/call",
        {"name": "plugin_mutating_tool", "arguments": {}},
        req_id=2,
    )
    assert blocked["result"]["isError"] is True
    assert "read-only" in blocked["result"]["content"][0]["text"].lower()
