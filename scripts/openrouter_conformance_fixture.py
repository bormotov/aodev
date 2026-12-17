"""Local HTTP upstream for the regular-server OpenRouter conformance profile."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from unittest.mock import patch
from urllib.parse import urlsplit

MODELS = ("fixture/Default", "fixture/Alternate:free")
CALL_ID = "call_openrouter_fixture"
TOOL_NAME = "ls"
TOOL_RESULT = "file fixture.txt"
REASONING = "Checking the workspace."
FINAL_TEXT = "The fixture file is present."
FAILURE_PROMPT = "Trigger the fixture stream error."
PRIVATE_ERROR = "upstream error body must stay private"
FIXTURE_URL_ENV = "CONFORMANCE_OPENROUTER_FIXTURE_URL"


def _stream(model: str, *, tool_result: bool, fail: bool) -> Iterator[str]:
    def choice(delta: dict, finish: str | None = None, **extra: object) -> str:
        chunk = {
            "id": "chatcmpl-openrouter-fixture",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            **extra,
        }
        return f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

    yield ": OPENROUTER PROCESSING\n\n"
    yield choice({"role": "assistant", "reasoning": REASONING})
    if tool_result:
        yield choice({"content": FINAL_TEXT})
        finish = "stop"
    else:
        for fragment in (
            {
                "index": 0,
                "id": CALL_ID,
                "type": "function",
                "function": {"name": TOOL_NAME, "arguments": '{"path":'},
            },
            {"index": 0, "function": {"arguments": '"."}'}},
        ):
            yield choice({"tool_calls": [fragment]})
        if fail:
            yield choice({}, "error", error={"code": 429, "message": PRIVATE_ERROR})
            yield "data: [DONE]\n\n"
            return
        finish = "tool_calls"
    yield choice({}, finish)
    yield choice(
        {},
        finish,
        usage={"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
    )
    yield "data: [DONE]\n\n"


def _check_chat(body: dict) -> tuple[bool, bool]:
    if body["stream"] is not True or body["model"] != MODELS[1]:
        raise ValueError("expected a streamed request for the selected nondefault model")
    messages = body["messages"]
    last = messages[-1]
    if last["role"] == "tool":
        if last["tool_call_id"] != CALL_ID or TOOL_RESULT not in last["content"]:
            raise ValueError("expected the tool result linked to its original call")
        previous = messages[-2]
        if previous["role"] != "assistant":
            raise ValueError("expected the assistant call before its result")
        call = previous["tool_calls"][0]
        if (
            call["id"] != CALL_ID
            or call["function"]["name"] != TOOL_NAME
            or json.loads(call["function"]["arguments"]) != {"path": "."}
        ):
            raise ValueError("expected the original assistant call")
        return True, False
    if last["role"] != "user" or not any(
        tool["function"]["name"] == TOOL_NAME for tool in body["tools"]
    ):
        raise ValueError("expected a user request with the workspace listing tool")
    return False, last["content"] == FAILURE_PROMPT


@contextmanager
def openrouter_fixture(direct_key: str) -> Iterator[str]:
    """Serve OpenRouter-shaped responses and record upstream method/path pairs."""
    requests: list[list[str]] = []

    class Handler(BaseHTTPRequestHandler):
        def _response(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, payload: dict, status: int = 200) -> None:
            self._response(
                json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json", status
            )

        def _authorized(self, path: str) -> bool:
            requests.append([self.command, path])
            if self.headers.get("Authorization") != f"Bearer {direct_key}":
                self._json({"error": {"code": 401, "message": "Invalid fixture key"}}, 401)
                return False
            return True

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/__fixture/requests":
                self._json({"requests": requests.copy()})
                return
            if path not in {"/api/v1/models", "/api/v1/key"}:
                self.send_error(404)
                return
            if not self._authorized(path):
                return
            if path == "/api/v1/key":
                self._json({"data": {"label": "fixture-key", "usage": 0, "is_free_tier": False}})
                return
            model_ids = (*MODELS, MODELS[1])
            self._json(
                {
                    "data": [
                        {
                            "id": model,
                            "architecture": {
                                "input_modalities": ["text"],
                                "output_modalities": ["text"],
                            },
                            "supported_parameters": ["tools"],
                        }
                        for model in model_ids
                    ]
                }
            )

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            if path != "/api/v1/chat/completions":
                self.send_error(404)
                return
            if not self._authorized(path):
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1_000_000:
                    raise ValueError("invalid request body size")
                body = json.loads(self.rfile.read(size))
                tool_result, fail = _check_chat(body)
            except (KeyError, IndexError, TypeError, ValueError):
                self._json({"error": {"code": 400, "message": "Invalid fixture request"}}, 400)
                return
            self._response(
                "".join(_stream(body["model"], tool_result=tool_result, fail=fail)).encode(),
                "text/event-stream",
            )

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def serve_openrouter_profile() -> None:
    """Run the real CLI, redirecting only its OpenRouter HTTP requests to the fixture."""
    import httpx
    from aodev_server.cli import app

    fixture = httpx.URL(os.environ[FIXTURE_URL_ENV])
    if fixture.scheme != "http" or fixture.host != "127.0.0.1" or fixture.port is None:
        raise ValueError("OpenRouter fixture must use an explicit loopback HTTP port")
    original_send = httpx.AsyncClient.send

    async def send(client: httpx.AsyncClient, request: httpx.Request, **kwargs) -> httpx.Response:
        if request.url.scheme == "https" and request.url.host == "openrouter.ai":
            request.url = request.url.copy_with(
                scheme=fixture.scheme, host=fixture.host, port=fixture.port
            )
        return await original_send(client, request, **kwargs)

    with patch.object(httpx.AsyncClient, "send", send):
        app(args=sys.argv[2:])
