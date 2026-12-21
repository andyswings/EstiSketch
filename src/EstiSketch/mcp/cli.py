"""Command-line entry points for EstiSketch's headless MCP server and bridge."""

from __future__ import annotations

import argparse
import sys
import threading
import warnings

from .headless_canvas import HeadlessCanvas, McpSession
from .tools import build_mcp_server
from .transports import LocalMcpHttpServer, run_stdio_server, run_stdio_to_http_bridge


def build_mcp_arg_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser for ``python -m EstiSketch.mcp``."""
    parser = argparse.ArgumentParser(
        prog="estisketch-mcp",
        description="Run EstiSketch's local Model Context Protocol (MCP) endpoint.",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--stdio",
        action="store_true",
        help="Serve MCP over newline-delimited stdin/stdout (default).",
    )
    mode.add_argument(
        "--http",
        action="store_true",
        help="Serve MCP over local-only Streamable HTTP on 127.0.0.1.",
    )
    mode.add_argument(
        "--connect",
        metavar="URL",
        help="Bridge stdio MCP clients to a running local EstiSketch HTTP URL.",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="TCP port for --http mode (default: 8765; 0 picks a free port).",
    )
    parser.add_argument(
        "--project",
        metavar="PATH",
        help="Optional .esk or .xml project file to load at startup.",
    )
    parser.add_argument(
        "--token",
        default="",
        help="Optional Bearer token required by --http or sent by --connect.",
    )
    parser.add_argument(
        "--read-only",
        action="store_true",
        help="Expose inspection tools only; reject mutating tool calls.",
    )
    parser.add_argument(
        "--no-plugins",
        action="store_true",
        help="Skip loading EstiSketch plugins into the headless MCP server.",
    )
    return parser


def _load_headless_mcp_providers(canvas: HeadlessCanvas) -> list[object]:
    """Lazily load enabled plugin MCP providers without importing GTK."""
    from types import SimpleNamespace

    try:
        from EstiSketch.plugins import PluginContext, PluginManager

        cfg_ns = SimpleNamespace(**canvas.config)
        ctx = PluginContext(canvas=canvas, config=cfg_ns)
        disabled_raw = canvas.config.get("DISABLED_PLUGINS")
        disabled = set(disabled_raw) if isinstance(disabled_raw, (list, tuple, set)) else set()
        PluginManager().load_all(ctx, disabled_plugins=disabled)
        return list(ctx.sorted_mcp_providers())
    except (ImportError, OSError, RuntimeError) as exc:
        warnings.warn(
            f"Failed to load plugin MCP providers in headless mode: {exc}",
            UserWarning,
            stacklevel=2,
        )
        return []


def main(argv: list[str] | None = None) -> int:
    """Run the headless MCP server or stdio-to-HTTP bridge."""
    parser = build_mcp_arg_parser()
    args = parser.parse_args(argv)

    if args.connect:
        run_stdio_to_http_bridge(args.connect, auth_token=args.token)
        return 0

    canvas = HeadlessCanvas()
    session = McpSession(canvas=canvas)
    if args.project:
        session.load_project_file(args.project)

    providers = () if args.no_plugins else _load_headless_mcp_providers(canvas)
    server = build_mcp_server(
        session,
        read_only=bool(args.read_only),
        mcp_providers=providers,
    )

    if args.http:
        http_server = LocalMcpHttpServer(
            mcp_server=server,
            host="127.0.0.1",
            port=int(args.port),
            auth_token=str(args.token or ""),
        )
        http_server.start()
        sys.stderr.write(f"EstiSketch MCP HTTP server listening on {http_server.endpoint_url}\n")
        sys.stderr.flush()
        stop_event = threading.Event()
        try:
            stop_event.wait()
        except KeyboardInterrupt:
            pass
        finally:
            http_server.stop()
        return 0

    run_stdio_server(server)
    return 0
