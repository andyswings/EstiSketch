"""GTK4 dialog for configuring and inspecting the local EstiSketch MCP server."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gtk  # noqa: E402

from EstiSketch import config  # noqa: E402
from EstiSketch.Dialogs.window_utils import present_child_window  # noqa: E402
from EstiSketch.mcp.transports import (  # noqa: E402
    build_client_config_snippet,
    generate_auth_token,
)


def show_mcp_dialog(parent: Gtk.Window | None, app: object) -> Gtk.Window:
    """Create and present the Local MCP Server control & snippet dialog.

    Args:
        parent: Parent application window for modal/transient attachment.
        app: ``EstimatorApp`` instance exposing ``config``,
            ``configure_mcp_server``, and ``_mcp_http_server``.

    Returns:
        The presented ``Gtk.Window`` instance.
    """
    existing = getattr(app, "_mcp_dialog", None)
    if existing is not None:
        existing.present()
        return existing

    win = Gtk.Window(
        title="Local MCP Server",
        transient_for=parent,
        modal=False,
        default_width=560,
        default_height=520,
    )
    app._mcp_dialog = win  # type: ignore[attr-defined]

    root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
    root.set_margin_top(16)
    root.set_margin_bottom(16)
    root.set_margin_start(16)
    root.set_margin_end(16)
    win.set_child(root)

    header = Gtk.Label(
        label="Local-Only Model Context Protocol (MCP) Endpoint",
        xalign=0.0,
    )
    header.add_css_class("heading")
    root.append(header)

    status_label = Gtk.Label(xalign=0.0)
    status_label.set_wrap(True)
    root.append(status_label)

    grid = Gtk.Grid(column_spacing=12, row_spacing=10)
    root.append(grid)

    cfg = getattr(app, "config")
    enabled_switch = Gtk.Switch(
        active=bool(getattr(cfg, "MCP_ENABLED", False)),
        halign=Gtk.Align.START,
    )
    grid.attach(Gtk.Label(label="Enable Local HTTP Server", xalign=0.0), 0, 0, 1, 1)
    grid.attach(enabled_switch, 1, 0, 1, 1)

    port_adj = Gtk.Adjustment(
        value=float(getattr(cfg, "MCP_PORT", 8765) or 8765),
        lower=1024,
        upper=65535,
        step_increment=1,
        page_increment=10,
    )
    port_spin = Gtk.SpinButton(adjustment=port_adj, digits=0)
    grid.attach(Gtk.Label(label="Loopback Port (127.0.0.1)", xalign=0.0), 0, 1, 1, 1)
    grid.attach(port_spin, 1, 1, 1, 1)

    ro_switch = Gtk.Switch(
        active=bool(getattr(cfg, "MCP_READ_ONLY", False)),
        halign=Gtk.Align.START,
    )
    grid.attach(Gtk.Label(label="Read-Only Mode", xalign=0.0), 0, 2, 1, 1)
    grid.attach(ro_switch, 1, 2, 1, 1)

    token_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
    token_entry = Gtk.Entry(
        text=str(getattr(cfg, "MCP_AUTH_TOKEN", "") or ""),
        hexpand=True,
        placeholder_text="Optional Bearer token",
    )
    gen_btn = Gtk.Button(label="Generate")
    clear_btn = Gtk.Button(label="Clear")
    token_row.append(token_entry)
    token_row.append(gen_btn)
    token_row.append(clear_btn)
    grid.attach(Gtk.Label(label="Bearer Auth Token", xalign=0.0), 0, 3, 1, 1)
    grid.attach(token_row, 1, 3, 1, 1)

    snippet_heading = Gtk.Label(
        label="MCP Client Configuration Snippet (JSON)",
        xalign=0.0,
    )
    snippet_heading.add_css_class("heading")
    root.append(snippet_heading)

    snippet_view = Gtk.TextView(editable=False, monospace=True)
    snippet_view.set_wrap_mode(Gtk.WrapMode.NONE)
    scroller = Gtk.ScrolledWindow(vexpand=True)
    scroller.set_child(snippet_view)
    root.append(scroller)

    def _refresh_view() -> None:
        http_srv = getattr(app, "_mcp_http_server", None)
        port_val = int(port_spin.get_value())
        if http_srv is not None and http_srv.is_running:
            ro_note = " (Read-Only)" if getattr(cfg, "MCP_READ_ONLY", False) else ""
            status_label.set_text(
                f"Status: Listening on {http_srv.endpoint_url}{ro_note}"
            )
            port_val = http_srv.port
        else:
            status_label.set_text(
                "Status: Stopped (headless CLI via `python -m EstiSketch.mcp` remains available)."
            )
        snippet = build_client_config_snippet(
            port=port_val,
            auth_token=token_entry.get_text().strip(),
            project_path=getattr(app, "current_filepath", None),
        )
        snippet_view.get_buffer().set_text(snippet)

    def _apply_settings(*_args: object) -> None:
        enabled = bool(enabled_switch.get_active())
        token_val = token_entry.get_text().strip()
        if enabled and not token_val:
            token_val = generate_auth_token()
            token_entry.set_text(token_val)
        cfg.MCP_ENABLED = enabled
        cfg.MCP_PORT = int(port_spin.get_value())
        cfg.MCP_READ_ONLY = bool(ro_switch.get_active())
        cfg.MCP_AUTH_TOKEN = token_val
        config.save_config(cfg.__dict__)
        configure_fn = getattr(app, "configure_mcp_server", None)
        if callable(configure_fn):
            configure_fn()
        _refresh_view()

    def _on_generate(_btn: Gtk.Button) -> None:
        token_entry.set_text(generate_auth_token())
        _refresh_view()

    def _on_clear(_btn: Gtk.Button) -> None:
        token_entry.set_text("")
        _refresh_view()

    def _on_copy(_btn: Gtk.Button) -> None:
        buf = snippet_view.get_buffer()
        text = buf.get_text(buf.get_start_iter(), buf.get_end_iter(), False)
        display = Gdk.Display.get_default()
        if display is not None:
            display.get_clipboard().set(text)

    gen_btn.connect("clicked", _on_generate)
    clear_btn.connect("clicked", _on_clear)
    token_entry.connect("changed", lambda *_a: _refresh_view())
    port_spin.connect("value-changed", lambda *_a: _refresh_view())

    btn_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
    btn_row.set_halign(Gtk.Align.END)

    plugin_ctx = getattr(app, "plugin_context", None)
    mcp_providers = sorted(
        list(getattr(plugin_ctx, "mcp_providers", []) or []),
        key=lambda spec: getattr(spec, "priority", 0),
        reverse=True,
    )
    ai_setup_cb = next(
        (
            cb
            for spec in mcp_providers
            if callable(cb := getattr(spec, "on_open_ai_setup", None))
        ),
        None,
    )
    if callable(ai_setup_cb):
        ai_setup_btn = Gtk.Button(label="Setup Local AI Wizard...")
        ai_setup_btn.connect("clicked", lambda *_a, cb=ai_setup_cb: cb())
        btn_row.append(ai_setup_btn)

    copy_btn = Gtk.Button(label="Copy Config")
    copy_btn.connect("clicked", _on_copy)
    apply_btn = Gtk.Button(label="Apply")
    apply_btn.add_css_class("suggested-action")
    apply_btn.connect("clicked", _apply_settings)
    close_btn = Gtk.Button(label="Close")
    close_btn.connect("clicked", lambda *_a: win.close())
    btn_row.append(copy_btn)
    btn_row.append(apply_btn)
    btn_row.append(close_btn)
    root.append(btn_row)

    def _on_close_request(*_args: object) -> bool:
        app._mcp_dialog = None  # type: ignore[attr-defined]
        return False

    win.connect("close-request", _on_close_request)
    _refresh_view()
    present_child_window(win, parent)
    return win
