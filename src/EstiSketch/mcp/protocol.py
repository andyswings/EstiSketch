"""Headless Model Context Protocol (MCP) JSON-RPC 2.0 server core.

This module implements the dependency-free JSON-RPC 2.0 protocol layer for
EstiSketch's local MCP server, supporting tool registration, resource lookup,
read-only enforcement, optional main-thread executor dispatch, and batch
requests.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Callable

from EstiSketch.version import __version__

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = (
    "2025-11-25",
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
)
DEFAULT_PROTOCOL_VERSION: str = SUPPORTED_PROTOCOL_VERSIONS[0]

JSONRPC_PARSE_ERROR: int = -32700
JSONRPC_INVALID_REQUEST: int = -32600
JSONRPC_METHOD_NOT_FOUND: int = -32601
JSONRPC_INVALID_PARAMS: int = -32602
JSONRPC_INTERNAL_ERROR: int = -32603

ToolHandler = Callable[[dict[str, object]], dict[str, object]]
ResourceReader = Callable[[str], tuple[str, str]]
ExecutorHook = Callable[[Callable[[], dict[str, object]]], dict[str, object]]


class McpError(Exception):
    """Structured error raised by MCP request handling or tool execution."""

    def __init__(
        self,
        message: str,
        code: int = JSONRPC_INVALID_PARAMS,
        data: object | None = None,
    ) -> None:
        """Initialize an MCP protocol or execution error.

        Args:
            message: Human-readable error message.
            code: JSON-RPC 2.0 numeric error code.
            data: Optional structured JSON-serializable detail payload.
        """
        super().__init__(message)
        self.message = message
        self.code = code
        self.data = data


@dataclass(frozen=True)
class McpToolSpec:
    """Definition of a single MCP tool exposed to clients."""

    name: str
    description: str
    input_schema: dict[str, object]
    handler: ToolHandler
    mutating: bool = False
    read_only_hint: bool = True
    destructive_hint: bool = False

    def to_mcp_dict(self) -> dict[str, object]:
        """Serialize the tool specification into an MCP `tools/list` entry."""
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.input_schema,
            "annotations": {
                "readOnlyHint": self.read_only_hint,
                "destructiveHint": self.destructive_hint,
            },
        }


@dataclass(frozen=True)
class McpResourceSpec:
    """Definition of a readable MCP resource."""

    uri: str
    name: str
    description: str
    mime_type: str
    reader: ResourceReader

    def to_mcp_dict(self) -> dict[str, object]:
        """Serialize the resource specification into an MCP `resources/list` entry."""
        return {
            "uri": self.uri,
            "name": self.name,
            "description": self.description,
            "mimeType": self.mime_type,
        }


def _jsonrpc_result(req_id: object, result: object) -> dict[str, object]:
    """Build a JSON-RPC 2.0 success response dictionary."""
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "result": result,
    }


def _jsonrpc_error(
    req_id: object,
    code: int,
    message: str,
    data: object | None = None,
) -> dict[str, object]:
    """Build a JSON-RPC 2.0 error response dictionary."""
    error_obj: dict[str, object] = {
        "code": code,
        "message": message,
    }
    if data is not None:
        error_obj["data"] = data
    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": error_obj,
    }


class McpServer:
    """In-process MCP JSON-RPC 2.0 server dispatcher."""

    def __init__(
        self,
        server_name: str = "EstiSketch",
        server_version: str = __version__,
        read_only: bool = False,
        executor: ExecutorHook | None = None,
    ) -> None:
        """Initialize an MCP server instance.

        Args:
            server_name: Server name advertised during `initialize`.
            server_version: Server version string advertised during `initialize`.
            read_only: When True, mutating tools return an MCP tool error instead
                of executing.
            executor: Optional callback used to marshal tool/resource execution
                onto a specific thread (for example, the GTK main loop).
        """
        self.server_name = server_name
        self.server_version = server_version
        self.read_only = read_only
        self.executor = executor
        self._tools: dict[str, McpToolSpec] = {}
        self._resources: dict[str, McpResourceSpec] = {}
        self.initialized: bool = False
        self.client_info: dict[str, object] = {}
        self.negotiated_protocol_version: str = DEFAULT_PROTOCOL_VERSION

    def register_tool(self, spec: McpToolSpec) -> None:
        """Register or replace an MCP tool definition."""
        self._tools[spec.name] = spec

    def register_resource(self, spec: McpResourceSpec) -> None:
        """Register or replace an MCP resource definition."""
        self._resources[spec.uri] = spec

    def list_tool_names(self) -> list[str]:
        """Return registered tool names in registration order."""
        return list(self._tools.keys())

    def list_resource_uris(self) -> list[str]:
        """Return registered resource URIs in registration order."""
        return list(self._resources.keys())

    def _run_via_executor(
        self,
        fn: Callable[[], dict[str, object]],
    ) -> dict[str, object]:
        """Execute a callable directly or through the configured executor."""
        if self.executor is None:
            return fn()
        return self.executor(fn)

    def handle_json_text(self, raw_text: str) -> str | None:
        """Parse and dispatch raw JSON-RPC text.

        Args:
            raw_text: Raw JSON string containing a single request, notification,
                or batch array.

        Returns:
            Serialized JSON response string, or `None` when the input consisted
            only of notifications.
        """
        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            err = _jsonrpc_error(None, JSONRPC_PARSE_ERROR, f"Parse error: {exc.msg}")
            return json.dumps(err)

        response = self.handle_payload(payload)
        if response is None:
            return None
        return json.dumps(response)

    def handle_payload(
        self,
        payload: object,
    ) -> dict[str, object] | list[dict[str, object]] | None:
        """Dispatch a decoded JSON-RPC 2.0 object or batch array.

        Args:
            payload: Decoded JSON value.

        Returns:
            A single JSON-RPC response dict, a non-empty list of response dicts
            for batch calls, or `None` when no response is required.
        """
        if isinstance(payload, list):
            if not payload:
                return _jsonrpc_error(
                    None,
                    JSONRPC_INVALID_REQUEST,
                    "Invalid Request: empty JSON-RPC batch",
                )
            responses: list[dict[str, object]] = []
            for item in payload:
                if not isinstance(item, dict):
                    responses.append(
                        _jsonrpc_error(
                            None,
                            JSONRPC_INVALID_REQUEST,
                            "Invalid Request: batch item must be a JSON object",
                        )
                    )
                    continue
                res = self.handle_single_request(item)
                if res is not None:
                    responses.append(res)
            return responses or None

        if not isinstance(payload, dict):
            return _jsonrpc_error(
                None,
                JSONRPC_INVALID_REQUEST,
                "Invalid Request: expected JSON object or array",
            )

        return self.handle_single_request(payload)

    def handle_single_request(self, request: dict[str, object]) -> dict[str, object] | None:
        """Handle a single JSON-RPC 2.0 request or notification dictionary."""
        has_id = "id" in request
        req_id = request.get("id")
        if has_id and req_id is not None and (
            isinstance(req_id, bool) or not isinstance(req_id, (str, int))
        ):
            return _jsonrpc_error(
                None,
                JSONRPC_INVALID_REQUEST,
                "Invalid Request: id must be a string, integer, or null",
            )

        if request.get("jsonrpc") != "2.0":
            return _jsonrpc_error(
                req_id if has_id else None,
                JSONRPC_INVALID_REQUEST,
                "Invalid Request: jsonrpc must equal '2.0'",
            )

        method = request.get("method")
        if not isinstance(method, str) or not method:
            return _jsonrpc_error(
                req_id if has_id else None,
                JSONRPC_INVALID_REQUEST,
                "Invalid Request: method must be a non-empty string",
            )

        params = request.get("params")
        if params is not None and not isinstance(params, dict):
            if has_id:
                return _jsonrpc_error(
                    req_id,
                    JSONRPC_INVALID_PARAMS,
                    "Invalid params: params must be an object",
                )
            return None

        param_dict: dict[str, object] = params if isinstance(params, dict) else {}

        # Notifications have no `id` field and must not produce a JSON-RPC reply.
        if not has_id:
            if method == "notifications/initialized":
                self.initialized = True
            return None

        try:
            result = self._dispatch_method(method, param_dict)
            return _jsonrpc_result(req_id, result)
        except McpError as exc:
            return _jsonrpc_error(req_id, exc.code, exc.message, exc.data)
        except Exception as exc:
            return _jsonrpc_error(
                req_id,
                JSONRPC_INTERNAL_ERROR,
                f"Internal server error: {exc}",
            )

    def _dispatch_method(self, method: str, params: dict[str, object]) -> dict[str, object]:
        """Route a JSON-RPC method name to its handler."""
        if method == "initialize":
            return self._handle_initialize(params)
        if method == "ping":
            return {}
        if method == "tools/list":
            return self._handle_tools_list(params)
        if method == "tools/call":
            return self._handle_tools_call(params)
        if method == "resources/list":
            return self._handle_resources_list(params)
        if method == "resources/read":
            return self._handle_resources_read(params)
        raise McpError(
            f"Method not found: {method}",
            code=JSONRPC_METHOD_NOT_FOUND,
        )

    def _handle_initialize(self, params: dict[str, object]) -> dict[str, object]:
        """Negotiate protocol version and return MCP server capabilities."""
        requested_version = params.get("protocolVersion")
        if isinstance(requested_version, str) and requested_version in SUPPORTED_PROTOCOL_VERSIONS:
            protocol_version = requested_version
        else:
            protocol_version = DEFAULT_PROTOCOL_VERSION

        client_info = params.get("clientInfo")
        if isinstance(client_info, dict):
            self.client_info = dict(client_info)

        self.negotiated_protocol_version = protocol_version
        self.initialized = True
        return {
            "protocolVersion": protocol_version,
            "capabilities": {
                "tools": {"listChanged": False},
                "resources": {"subscribe": False, "listChanged": False},
            },
            "serverInfo": {
                "name": self.server_name,
                "version": self.server_version,
            },
            "instructions": (
                "Local EstiSketch MCP server. Coordinates default to inches unless "
                "a `unit` argument or measurement string (e.g. \"12' 6\\\"\", \"3.5 m\") "
                "is supplied."
            ),
        }

    def _handle_tools_list(self, _params: dict[str, object]) -> dict[str, object]:
        """Return all registered MCP tools."""
        return {
            "tools": [spec.to_mcp_dict() for spec in self._tools.values()],
        }

    def _handle_tools_call(self, params: dict[str, object]) -> dict[str, object]:
        """Invoke a registered tool and format its MCP CallToolResult payload."""
        name = params.get("name")
        if not isinstance(name, str) or not name:
            raise McpError("tools/call requires a non-empty string 'name'")

        spec = self._tools.get(name)
        if spec is None:
            raise McpError(f"Unknown tool: {name}", code=JSONRPC_INVALID_PARAMS)

        arguments_raw = params.get("arguments")
        if arguments_raw is None:
            arguments: dict[str, object] = {}
        elif isinstance(arguments_raw, dict):
            arguments = dict(arguments_raw)
        else:
            raise McpError("tools/call 'arguments' must be an object")

        if self.read_only and spec.mutating:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps(
                            {
                                "error": f"Tool '{name}' is blocked while read-only mode is enabled.",
                            }
                        ),
                    }
                ],
                "isError": True,
            }

        try:
            payload = self._run_via_executor(lambda: spec.handler(arguments))
        except McpError as exc:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps({"error": exc.message, "code": exc.code}),
                    }
                ],
                "isError": True,
            }
        except (ValueError, KeyError, OSError, TypeError) as exc:
            return {
                "content": [
                    {
                        "type": "text",
                        "text": json.dumps({"error": str(exc)}),
                    }
                ],
                "isError": True,
            }

        return {
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(payload, indent=2),
                }
            ],
            "structuredContent": payload,
            "isError": False,
        }

    def _handle_resources_list(self, _params: dict[str, object]) -> dict[str, object]:
        """Return all registered MCP resources."""
        return {
            "resources": [spec.to_mcp_dict() for spec in self._resources.values()],
        }

    def _handle_resources_read(self, params: dict[str, object]) -> dict[str, object]:
        """Read a registered resource by URI."""
        uri = params.get("uri")
        if not isinstance(uri, str) or not uri:
            raise McpError("resources/read requires a non-empty string 'uri'")

        spec = self._resources.get(uri)
        if spec is None:
            raise McpError(f"Unknown resource URI: {uri}", code=JSONRPC_INVALID_PARAMS)

        def _read() -> dict[str, object]:
            mime_type, text = spec.reader(uri)
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": mime_type,
                        "text": text,
                    }
                ]
            }

        return self._run_via_executor(_read)
