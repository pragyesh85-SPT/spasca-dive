"""A small MCP server on 127.0.0.1, so the tools share one process with the
overlay and the stop flag. A random token keeps other programs out."""

from __future__ import annotations

import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable

MAX_BODY = 8_000_000


class ToolServer:
    def __init__(self, tools: list[dict], call: Callable[[str, dict], dict]) -> None:
        self.token = secrets.token_urlsafe(32)
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_args) -> None:
                pass

            def _reply(self, status: int, body: dict | None = None) -> None:
                data = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._reply(405)

            do_DELETE = do_GET

            def do_POST(self) -> None:
                size = int(self.headers.get("Content-Length") or 0)
                given = self.headers.get("Authorization", "").encode()
                # A web page always sends Origin; Claude Code does not.
                if self.headers.get("Origin") or not hmac.compare_digest(given, f"Bearer {outer.token}".encode()):
                    self.close_connection = True
                    return self._reply(403)
                if size > MAX_BODY:
                    self.close_connection = True
                    return self._reply(413)
                try:
                    message = json.loads(self.rfile.read(size))
                except ValueError:
                    return self._reply(400)
                if not isinstance(message, dict) or "id" not in message:
                    return self._reply(202)
                self._reply(200, outer.answer(message))

        self._tools, self._call = tools, call
        class Server(ThreadingHTTPServer):
            def handle_error(self, _request, _address) -> None:
                pass  # Claude Code closing its end is normal

        self._http = Server(("127.0.0.1", 0), Handler)
        self._http.daemon_threads = True
        threading.Thread(target=self._http.serve_forever, daemon=True, name="tools").start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self._http.server_address[1]}/mcp"

    def answer(self, message: dict) -> dict:
        method, params = message.get("method"), message.get("params") or {}
        base = {"jsonrpc": "2.0", "id": message["id"]}
        if method == "initialize":
            return base | {"result": {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}}, "serverInfo": {"name": "desk", "version": "1"}}}
        if method == "ping":
            return base | {"result": {}}
        if method == "tools/list":
            return base | {"result": {"tools": self._tools}}
        if method == "tools/call":
            return base | {"result": self._call(str(params.get("name")), params.get("arguments") or {})}
        return base | {"error": {"code": -32601, "message": f"no method {method}"}}

    def close(self) -> None:
        self._http.shutdown()
        self._http.server_close()
