"""In-process mock LLM provider for end-to-end tests (ported from mock-provider.mjs)."""
from __future__ import annotations

import json
import threading
from typing import Any, cast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

OPENAI_MODELS = [
    {
        "id": "mock-vision-1",
        "display_name": "Mock Vision One",
        "context_length": 200000,
        "max_output_tokens": 32000,
        "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
        "supported_parameters": ["tools", "reasoning", "reasoning_effort"],
    },
    {
        "id": "mock-text-1",
        "context_length": 128000,
        "max_output_tokens": 16384,
        "supported_parameters": ["tools"],
    },
    *[
        {
            "id": f"flat-{chr(97 + index)}",
            "context_length": 999999,
            "max_output_tokens": 32768,
        }
        for index in range(7)
    ],
    {"id": "text-embedding-3-large", "context_length": 8192},
]

# Handcrafted body on purpose: 1e400 parses to Infinity, 1e300 is finite
# but beyond the Date range — both used to crash .toISOString().
WEIRD_MODELS_TEXT = (
    '{"data":['
    '{"id":"weird-inf","created":1e400},'
    '{"id":"weird-huge","created":1e300},'
    '{"id":"weird-ok","created":1735689600}'
    "]}"
)


class _MockServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, server_address: Any, handler: Any) -> None:
        super().__init__(server_address, handler)
        self.hits: list[dict[str, Any]] = []


class _MockHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format, *args):  # noqa: A002
        return

    def _read_body(self):
        length_header = self.headers.get("content-length")
        try:
            length = int(length_header) if length_header else 0
        except ValueError:
            length = 0
        if length <= 0:
            return b""
        return self.rfile.read(length)

    def _send_json(self, status, payload):
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        self._send_text(status, text)

    def _send_text(self, status, text):
        data = text.encode("utf-8")
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.send_header("connection", "close")
        self.end_headers()
        self.wfile.write(data)
        self.close_connection = True

    def _handle(self):
        path = urlsplit(self.path).path
        body_text = self._read_body().decode("utf-8", errors="replace")
        body = None
        if body_text:
            try:
                body = json.loads(body_text)
            except (ValueError, TypeError):
                body = None
        cast(_MockServer, self.server).hits.append({"method": self.command, "path": path, "body": body})
        headers = {key.lower(): value for key, value in self.headers.items()}
        json_response = self._send_json

        if path == "/v1/models":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(200, {"data": OPENAI_MODELS})

        if path == "/many/v1/models":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(200, {"data": [{"id": f"many-{index}"} for index in range(5001)]})

        if path == "/weird/v1/models":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return self._send_text(200, WEIRD_MODELS_TEXT)

        if path == "/caps/v1/models":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(
                200,
                {
                    "data": [
                        {
                            "id": "caps-all",
                            "name": "Caps All",
                            "context_length": 128000,
                            "max_output_tokens": 16000,
                            "architecture": {
                                "input_modalities": ["text", "image", "video", "file"],
                                "output_modalities": ["text"],
                            },
                            "supported_parameters": [
                                "tools",
                                "reasoning",
                                "reasoning_effort",
                                "structured_outputs",
                                "web_search_options",
                            ],
                            "reasoning_efforts": ["low", "high"],
                        },
                        {
                            "id": "caps-text",
                            "name": "Caps Text",
                            "context_length": 64000,
                            "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                            "supported_parameters": [],
                        },
                    ],
                },
            )

        if path == "/deepseek/v1/models":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(
                200,
                {
                    "object": "list",
                    "data": [
                        {
                            "id": "ds-flash",
                            "object": "model",
                            "owned_by": "deepseek",
                            "name": "DeepSeek Flash",
                            "context_window": 1048576,
                            "max_output_tokens": 393216,
                            "input_modalities": ["text", "image"],
                            "output_modalities": ["text"],
                            "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"},
                        },
                        {
                            "id": "ds-pro",
                            "object": "model",
                            "owned_by": "deepseek",
                            "name": "DeepSeek Pro",
                            "context_window": 1048576,
                            "max_output_tokens": 393216,
                            "input_modalities": ["text"],
                            "output_modalities": ["text"],
                            "effort": {"supported_levels": ["low", "high", "max"], "default_level": "high"},
                        },
                    ],
                },
            )

        if path == "/v1/chat/completions":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            model = body.get("model") if isinstance(body, dict) else ""
            model = model or ""
            has_image = False
            if isinstance(body, dict):
                messages = body.get("messages")
                if isinstance(messages, list) and messages and isinstance(messages[0], dict):
                    content = messages[0].get("content")
                    if isinstance(content, list):
                        has_image = any(
                            isinstance(part, dict) and part.get("type") == "image_url" for part in content
                        )
            if has_image and model == "mock-text-1":
                return json_response(400, {"error": {"message": "image input is not supported by this model"}})
            return json_response(200, {"choices": [{"message": {"role": "assistant", "content": "pong"}}]})

        if path == "/v1/responses":
            if headers.get("authorization") != "Bearer test-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(200, {"output": [{"content": [{"type": "output_text", "text": "pong"}]}]})

        if path == "/anthropic/v1/models":
            if headers.get("x-api-key") != "anthropic-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(
                200,
                {
                    "data": [
                        {
                            "id": "mock-claude-3-5-sonnet",
                            "display_name": "Mock Claude One",
                            "created_at": "2026-01-01T00:00:00Z",
                        }
                    ],
                    "has_more": False,
                    "last_id": None,
                },
            )

        if path == "/anthropic/v1/messages":
            if headers.get("x-api-key") != "anthropic-key":
                return json_response(401, {"error": {"message": "bad key"}})
            return json_response(200, {"content": [{"type": "text", "text": "pong"}]})

        return json_response(404, {"error": {"message": "not found"}})

    do_GET = _handle
    do_POST = _handle
    do_PUT = _handle
    do_PATCH = _handle
    do_DELETE = _handle
    do_HEAD = _handle


class MockProvider:
    def __init__(self, server: _MockServer) -> None:
        self._server = server
        port = server.server_address[1]
        self.url = f"http://127.0.0.1:{port}"
        self.hits = server.hits
        self._thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        self._thread.start()
        self._closed = False

    def close(self):
        if self._closed:
            return
        self._closed = True
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


def start_mock_provider() -> MockProvider:
    server = _MockServer(("127.0.0.1", 0), _MockHandler)
    return MockProvider(server)
