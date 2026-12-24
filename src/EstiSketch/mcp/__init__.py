"""Zero-dependency local Model Context Protocol (MCP) package for EstiSketch."""

from __future__ import annotations

from .headless_canvas import HeadlessCanvas, McpSession
from .protocol import (
    DEFAULT_PROTOCOL_VERSION,
    SUPPORTED_PROTOCOL_VERSIONS,
    McpError,
    McpResourceSpec,
    McpServer,
    McpToolSpec,
)
from .tools import build_mcp_server
from .transports import (
    MAX_BODY_BYTES,
    LocalMcpHttpServer,
    build_client_config_snippet,
    generate_auth_token,
    run_stdio_server,
    run_stdio_to_http_bridge,
)

__all__ = [
    "DEFAULT_PROTOCOL_VERSION",
    "HeadlessCanvas",
    "LocalMcpHttpServer",
    "MAX_BODY_BYTES",
    "McpError",
    "McpResourceSpec",
    "McpServer",
    "McpSession",
    "McpToolSpec",
    "SUPPORTED_PROTOCOL_VERSIONS",
    "build_client_config_snippet",
    "build_mcp_server",
    "generate_auth_token",
    "run_stdio_server",
    "run_stdio_to_http_bridge",
]
