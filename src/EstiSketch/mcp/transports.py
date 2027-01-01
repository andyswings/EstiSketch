"""Local-only ``stdio`` and Streamable HTTP transports for EstiSketch MCP."""

from __future__ import annotations

import contextlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import secrets
import sys
import threading
from typing import TextIO
import urllib.error
import urllib.parse
import urllib.request

from .protocol import McpServer

MAX_BODY_BYTES: int = 10 * 1024 * 1024  # 10 MB
_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})


def generate_auth_token() -> str:
    """Return a cryptographically strong bearer token for local HTTP MCP access."""
    return secrets.token_urlsafe(24)


def is_allowed_origin(origin: str | None) -> bool:
    """Validate that an HTTP ``Origin`` header is absent or a loopback HTTP(S) origin.

    Explicitly rejects ``Origin: null`` to prevent CSRF from sandboxed iframes or ``data:`` pages.
    """
    if origin is None or not origin.strip():
        return True
    cleaned = origin.strip()
    if cleaned.lower() == "null":
        return False
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").lower()
    return hostname in _LOOPBACK_HOSTS


def is_allowed_host(host_header: str | None) -> bool:
    """Validate that an HTTP ``Host`` header targets a loopback hostname (anti-DNS-rebinding)."""
    if host_header is None or not host_header.strip():
        return False
    cleaned = host_header.strip()
    if any(ch in cleaned for ch in ("/", "\\", "@", " ", "\r", "\n")):
        return False
    try:
        parsed = urllib.parse.urlparse(f"http://{cleaned}")
        hostname = (parsed.hostname or "").lower()
    except ValueError:
        return False
    return hostname in _LOOPBACK_HOSTS


def is_json_content_type(content_type: str | None) -> bool:
    """Return ``True`` when the HTTP ``Content-Type`` header specifies ``application/json``."""
    if content_type is None or not content_type.strip():
        return False
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type == "application/json"


def build_client_config_snippet(
    port: int,
    auth_token: str = "",
    project_path: str | None = None,
    python_exe: str | None = None,
) -> str:
    """Build a JSON MCP client configuration snippet for HTTP and stdio usage."""
    exe = python_exe or sys.executable or "python3"
    stdio_args = ["-m", "EstiSketch.mcp"]
    if project_path:
        stdio_args.extend(["--project", project_path])

    http_entry: dict[str, object] = {
        "type": "http",
        "url": f"http://127.0.0.1:{port}/mcp",
    }
    if auth_token:
        http_entry["headers"] = {
            "Authorization": f"Bearer {auth_token}",
        }

    payload = {
        "mcpServers": {
            "estisketch-live": http_entry,
            "estisketch-headless": {
                "command": exe,
                "args": stdio_args,
            },
        }
    }
    return json.dumps(payload, indent=2)


def run_stdio_server(
    server: McpServer,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> None:
    """Run newline-delimited JSON-RPC 2.0 MCP transport over ``stdin``/``stdout``."""
    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout

    while True:
        line = in_stream.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue
        with contextlib.redirect_stdout(io.StringIO()):
            response = server.handle_json_text(stripped)
        if response is not None:
            out_stream.write(response + "\n")
            out_stream.flush()


def run_stdio_to_http_bridge(
    url: str,
    auth_token: str = "",
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
) -> None:
    """Bridge ``stdio`` MCP clients to a running local EstiSketch HTTP endpoint."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in ("http", "https") or (parsed.hostname or "").lower() not in _LOOPBACK_HOSTS:
        raise ValueError(
            "EstiSketch MCP bridge only permits loopback URLs "
            f"(127.0.0.1, localhost, ::1), got {url!r}."
        )

    in_stream = stdin or sys.stdin
    out_stream = stdout or sys.stdout

    while True:
        line = in_stream.readline()
        if not line:
            break
        stripped = line.strip()
        if not stripped:
            continue

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if auth_token:
            headers["Authorization"] = f"Bearer {auth_token}"

        req = urllib.request.Request(
            url,
            data=stripped.encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                body = resp.read().decode("utf-8").strip()
                if body:
                    out_stream.write(body + "\n")
                    out_stream.flush()
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace").strip()
            if err_body:
                out_stream.write(err_body + "\n")
                out_stream.flush()
            else:
                out_stream.write(
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": None,
                            "error": {
                                "code": -32000,
                                "message": f"HTTP {exc.code}: {exc.reason}",
                            },
                        }
                    ) + "\n"
                )
                out_stream.flush()


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Loopback HTTP server with quick socket reuse for desktop restarts."""

    allow_reuse_address = True
    daemon_threads = True


class LocalMcpHttpServer:
    """Thread-backed loopback Streamable HTTP server for ``/mcp`` JSON-RPC calls."""

    def __init__(
        self,
        mcp_server: McpServer,
        host: str = "127.0.0.1",
        port: int = 8765,
        auth_token: str = "",
        *,
        allow_unauthenticated: bool = False,
    ) -> None:
        """Initialize a local HTTP MCP listener bound strictly to ``127.0.0.1``.

        Args:
            mcp_server: Dispatcher serving JSON-RPC requests.
            host: Must equal ``"127.0.0.1"``; any other bind host raises ``ValueError``.
            port: TCP port (``0`` selects an ephemeral free port).
            auth_token: Bearer token required in ``Authorization`` header.
            allow_unauthenticated: Explicit opt-in required if ``auth_token`` is empty.
        """
        if host != "127.0.0.1":
            raise ValueError(
                f"LocalMcpHttpServer refuses to bind non-loopback host {host!r}; "
                "only '127.0.0.1' is permitted."
            )
        cleaned_token = str(auth_token or "").strip()
        if not cleaned_token and not allow_unauthenticated:
            raise ValueError(
                "LocalMcpHttpServer requires a non-empty auth_token "
                "unless allow_unauthenticated=True."
            )
        self.mcp_server = mcp_server
        self.host = host
        self.requested_port = int(port)
        self.auth_token = cleaned_token
        self._httpd: _QuietThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    @property
    def is_running(self) -> bool:
        """Return whether the background HTTP server socket is active."""
        return self._httpd is not None

    @property
    def port(self) -> int:
        """Return the active bound TCP port (or requested port before start)."""
        if self._httpd is not None:
            return int(self._httpd.server_address[1])
        return self.requested_port

    @property
    def endpoint_url(self) -> str:
        """Return the full local HTTP URL (``http://127.0.0.1:<port>/mcp``)."""
        return f"http://{self.host}:{self.port}/mcp"

    def start(self) -> None:
        """Bind the loopback socket and begin serving in a daemon thread."""
        with self._lock:
            if self._httpd is not None:
                return

            mcp_server = self.mcp_server
            expected_token = self.auth_token

            class _McpRequestHandler(BaseHTTPRequestHandler):
                protocol_version = "HTTP/1.1"

                def log_message(self, format: str, *args: object) -> None:  # noqa: A002
                    """Suppress noisy stderr HTTP access logs."""

                def _send_bytes(
                    self,
                    status: int,
                    body: bytes,
                    content_type: str = "application/json",
                    extra_headers: dict[str, str] | None = None,
                ) -> None:
                    self.send_response(status)
                    self.send_header("Content-Type", content_type)
                    self.send_header("Content-Length", str(len(body)))
                    self.send_header("Cache-Control", "no-store")
                    if extra_headers:
                        for k, v in extra_headers.items():
                            self.send_header(k, v)
                    self.end_headers()
                    if body:
                        self.wfile.write(body)

                def _check_security(self) -> bool:
                    host_hdr = self.headers.get("Host")
                    if not is_allowed_host(host_hdr):
                        payload = json.dumps({"error": "Forbidden Host"}).encode("utf-8")
                        self._send_bytes(403, payload)
                        return False
                    origin = self.headers.get("Origin")
                    if not is_allowed_origin(origin):
                        payload = json.dumps({"error": "Forbidden Origin"}).encode("utf-8")
                        self._send_bytes(403, payload)
                        return False
                    if expected_token:
                        auth = self.headers.get("Authorization", "")
                        prefix = "Bearer "
                        supplied = auth[len(prefix):] if auth.startswith(prefix) else ""
                        if not hmac.compare_digest(supplied, expected_token):
                            payload = json.dumps({"error": "Unauthorized"}).encode("utf-8")
                            self._send_bytes(
                                401,
                                payload,
                                extra_headers={"WWW-Authenticate": "Bearer"},
                            )
                            return False
                    return True

                def do_GET(self) -> None:
                    if self.path.split("?", 1)[0] != "/mcp":
                        self._send_bytes(404, b'{"error": "Not Found"}')
                        return
                    if not self._check_security():
                        return
                    self._send_bytes(
                        405,
                        b'{"error": "Method Not Allowed: use POST /mcp"}',
                        extra_headers={"Allow": "POST"},
                    )

                def do_POST(self) -> None:
                    if self.path.split("?", 1)[0] != "/mcp":
                        self._send_bytes(404, b'{"error": "Not Found"}')
                        return
                    if not self._check_security():
                        return
                    if not is_json_content_type(self.headers.get("Content-Type")):
                        self._send_bytes(
                            415,
                            b'{"error": "Unsupported Media Type: expected application/json"}',
                        )
                        return

                    content_len_hdr = self.headers.get("Content-Length")
                    if content_len_hdr is None:
                        self._send_bytes(411, b'{"error": "Content-Length required"}')
                        return
                    try:
                        content_len = int(content_len_hdr)
                    except ValueError:
                        self._send_bytes(400, b'{"error": "Invalid Content-Length"}')
                        return
                    if content_len < 0 or content_len > MAX_BODY_BYTES:
                        self._send_bytes(413, b'{"error": "Request payload too large"}')
                        return

                    raw_bytes = self.rfile.read(content_len)
                    if len(raw_bytes) > MAX_BODY_BYTES:
                        self._send_bytes(413, b'{"error": "Request payload too large"}')
                        return

                    raw_text = raw_bytes.decode("utf-8", errors="replace")
                    response_text = mcp_server.handle_json_text(raw_text)
                    if response_text is None:
                        self._send_bytes(202, b"")
                        return
                    self._send_bytes(200, response_text.encode("utf-8"))

            httpd = _QuietThreadingHTTPServer((self.host, self.requested_port), _McpRequestHandler)
            thread = threading.Thread(
                target=httpd.serve_forever,
                name="estisketch-mcp-http",
                daemon=True,
            )
            self._httpd = httpd
            self._thread = thread
            thread.start()

    def stop(self) -> None:
        """Stop the HTTP listener thread and close its socket cleanly."""
        with self._lock:
            httpd = self._httpd
            thread = self._thread
            self._httpd = None
            self._thread = None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None and thread.is_alive():
            thread.join(timeout=2.0)
