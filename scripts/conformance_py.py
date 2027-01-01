"""Run the conformance suite against a locally-started Python server.

Starts ``aodev serve`` on loopback, waits for it to become ready, then runs
the black-box conformance tests from ``api/conformance`` against
``CONFORMANCE_BASE_URL`` (default ``http://127.0.0.1:8000/v1``). The server
is shut down when the suite finishes (or on failure).

Usage::

    uv run python scripts/conformance_py.py
    CONFORMANCE_TOKEN=test-token uv run python scripts/conformance_py.py
    AODEV_CONFORMANCE_OLLAMA=1 uv run python scripts/conformance_py.py
    AODEV_CONFORMANCE_REFLECTION=1 uv run python scripts/conformance_py.py
    AODEV_CONFORMANCE_OPENROUTER=1 uv run python scripts/conformance_py.py
    AODEV_CONFORMANCE_OPENCODE=1 uv run python scripts/conformance_py.py
    AODEV_CONFORMANCE_CONFIG_SEED=1 uv run python scripts/conformance_py.py
    CONFORMANCE_BASE_URL=http://127.0.0.1:9000/v1 uv run python scripts/conformance_py.py

``AODEV_E2E_CHANGE_PLANS=1`` adds the authorized deterministic proposer (the
``plan-proposer`` Agent, its host-managed creation grant and the
``plan-fixture`` backend) to ``--serve-authenticated``, which the WebUI
end-to-end suite uses to review live change plans in the browser.

``AODEV_CONFORMANCE_CONFIG_SEED=1`` runs the tolerate-and-seed checks against a
disposable regular server whose managed file carries a missing supported kind
and opaque entries. The launcher orchestrates the startup and the restart
outside the HTTP tests; raw preservation of the opaque values is verified in
the Python server tests.

With ``CONFORMANCE_TOKEN`` set, ``AODEV_CONFORMANCE_DELEGATION=1`` enables the
durable delegation fixture on the authenticated conformance server. The same
flag enables the delegation Playwright spec.

Exits with the conformance suite's exit code.
"""

from __future__ import annotations

import asyncio
import atexit
import json
import os
import secrets
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@contextmanager
def _ollama_fixture() -> Iterator[str]:
    """Serve in-memory Ollama tags and accept changes from the conformance tests."""
    models = ("fixture-default:latest", "fixture-alternate:8b")
    requested_models: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/requests":
                payload = json.dumps({"models": requested_models}, ensure_ascii=False).encode(
                    "utf-8"
                )
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            if self.path != "/api/tags":
                self.send_error(404)
                return
            payload = json.dumps(
                {"models": [{"name": model} for model in models]}, ensure_ascii=False
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_POST(self) -> None:
            if self.path != "/api/chat":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(size))
                model = body["model"]
                if not isinstance(model, str) or not model:
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                self.send_error(400)
                return
            requested_models.append(model)
            if model not in models:
                payload = json.dumps(
                    {"error": f"model '{model}' not found"}, ensure_ascii=False
                ).encode("utf-8")
                self.send_response(404)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            payload = (
                json.dumps(
                    {
                        "model": model,
                        "message": {"role": "assistant", "content": "fixture reply"},
                        "done": True,
                        "done_reason": "stop",
                    },
                    ensure_ascii=False,
                ).encode("utf-8")
                + b"\n"
            )
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_PUT(self) -> None:
            nonlocal models
            if self.path != "/catalog":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 4096:
                    raise ValueError
                values = json.loads(self.rfile.read(size))
                if not isinstance(values, list) or not all(
                    isinstance(model, str) and model for model in values
                ):
                    raise ValueError
            except ValueError:
                self.send_error(400)
                return
            models = tuple(values)
            self.send_response(204)
            self.end_headers()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


REFLECTION_MODELS = ("reflection-fixture-a", "reflection-fixture-b")
REFLECTION_DEFAULT_MODEL = "reflection-fixture-b"
REFLECTION_TOOL_NAME = "reflection_lookup"
REFLECTION_CALL_ID = "call_fixture_1"
REFLECTION_REASONING = "Considering the request."
REFLECTION_TEXT = "Looking that up."
REFLECTION_FINAL_TEXT = "The lookup completed."


def _reflection_chunk(model: str, delta: dict, *, finish: str | None = None) -> dict[str, object]:
    return {
        "id": "chatcmpl-fixture",
        "object": "chat.completion.chunk",
        "model": model,
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
    }


def _reflection_frame(payload: dict[str, object] | str) -> str:
    data = (
        payload
        if isinstance(payload, str)
        else json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    )
    return f"data: {data}\n\n"


def _reflection_frames(messages: list, model: str) -> list[str]:
    """Deterministic SSE: one fragmented tool call, then a final answer.

    A request carrying a tool message answers with the final text; every
    other request asks for the same deterministic tool call first.
    """
    has_tool_result = any(
        isinstance(message, dict) and message.get("role") == "tool" for message in messages
    )
    frames = [
        _reflection_frame(_reflection_chunk(model, {"reasoning_content": REFLECTION_REASONING}))
    ]
    if has_tool_result:
        finish = "stop"
        frames.append(
            _reflection_frame(_reflection_chunk(model, {"content": REFLECTION_FINAL_TEXT}))
        )
    else:
        finish = "tool_calls"
        frames.append(_reflection_frame(_reflection_chunk(model, {"content": REFLECTION_TEXT})))
        frames.append(
            _reflection_frame(
                _reflection_chunk(
                    model,
                    {
                        "tool_calls": [
                            {
                                "index": 0,
                                "id": REFLECTION_CALL_ID,
                                "type": "function",
                                "function": {"name": REFLECTION_TOOL_NAME, "arguments": ""},
                            }
                        ]
                    },
                )
            )
        )
        for fragment in ('{"query":', ' "fixture"}'):
            frames.append(
                _reflection_frame(
                    _reflection_chunk(
                        model, {"tool_calls": [{"index": 0, "function": {"arguments": fragment}}]}
                    )
                )
            )
    frames.append(_reflection_frame(_reflection_chunk(model, {}, finish=finish)))
    frames.append(
        _reflection_frame(
            {
                "id": "chatcmpl-fixture",
                "object": "chat.completion.chunk",
                "model": model,
                "choices": [],
                "usage": {"prompt_tokens": 12, "completion_tokens": 6, "total_tokens": 18},
            }
        )
    )
    frames.append(_reflection_frame("[DONE]"))
    return frames


@contextmanager
def _reflection_fixture() -> Iterator[str]:
    """Serve the hosted Reflection API surface for the conformance tests.

    Implements ``GET /models``, ``GET /models/{id}`` and a streaming
    ``POST /chat/completions`` with a deterministic tool round trip.
    ``GET /requests`` replays every recorded chat request for assertions.
    """
    recorded: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            path = self.path.split("?", 1)[0]
            if path == "/requests":
                self._send_json({"requests": recorded})
                return
            if path == "/models":
                self._send_json(
                    {
                        "object": "list",
                        "data": [
                            {"id": model, "object": "model", "owned_by": "fixture"}
                            for model in REFLECTION_MODELS
                        ],
                    }
                )
                return
            prefix = "/models/"
            if path.startswith(prefix):
                model_id = unquote(path[len(prefix) :])
                if model_id in REFLECTION_MODELS:
                    self._send_json({"id": model_id, "object": "model", "owned_by": "fixture"})
                else:
                    self._send_json(
                        {"error": {"code": "model_not_found", "message": "unknown model"}},
                        status=404,
                    )
                return
            self.send_error(404)

        def do_POST(self) -> None:
            path = self.path.split("?", 1)[0]
            if path != "/chat/completions":
                self.send_error(404)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1_000_000:
                    raise ValueError
                body = json.loads(self.rfile.read(size))
                model = body["model"]
                messages = body["messages"]
                if not isinstance(model, str) or not model:
                    raise ValueError
                if not isinstance(messages, list):
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                self.send_error(400)
                return
            recorded.append(
                {
                    "model": model,
                    "messages": messages,
                    "tools": body.get("tools") or [],
                    "authorization": self.headers.get("Authorization"),
                    "missing_reasoning_strategy": self.headers.get(
                        "Reflection-Missing-Reasoning-Strategy"
                    ),
                }
            )
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for frame in _reflection_frames(messages, model):
                self.wfile.write(frame.encode())
                self.wfile.flush()

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


OPENCODE_MODELS = ("fixture/Default", "fixture/Alternate")
OPENCODE_DEFAULT_MODEL = OPENCODE_MODELS[0]
OPENCODE_SELECTED_MODEL = OPENCODE_MODELS[1]
OPENCODE_TOOL_NAME = "ls"
OPENCODE_CALL_ID = "call_opencode_fixture"
OPENCODE_TOOL_RESULT = "fixture.txt"
OPENCODE_REASONING = "Checking the workspace."
OPENCODE_FINAL_TEXT = "The fixture file is present."
OPENCODE_FAILURE_PROMPT = "Trigger the fixture stream error."
OPENCODE_PRIVATE_ERROR = "upstream error body must stay private"
OPENCODE_FIXTURE_URL_ENV = "CONFORMANCE_OPENCODE_FIXTURE_URL"


def _opencode_stream(model: str, *, tool_result: bool, fail: bool) -> Iterator[str]:
    def choice(delta: dict, finish: str | None = None, **extra: object) -> str:
        chunk = {
            "id": "chatcmpl-opencode-fixture",
            "object": "chat.completion.chunk",
            "created": 0,
            "model": model,
            "choices": [{"index": 0, "delta": delta, "finish_reason": finish}],
            **extra,
        }
        return f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"

    yield ": OPENCODE PROCESSING\n\n"
    yield choice({"role": "assistant", "reasoning_content": OPENCODE_REASONING})
    if tool_result:
        yield choice({"content": OPENCODE_FINAL_TEXT})
        finish = "stop"
    else:
        for fragment in (
            {
                "index": 0,
                "id": OPENCODE_CALL_ID,
                "type": "function",
                "function": {"name": OPENCODE_TOOL_NAME, "arguments": '{"path":'},
            },
            {"index": 0, "function": {"arguments": '"."}'}},
        ):
            yield choice({"tool_calls": [fragment]})
        if fail:
            yield choice({}, "error", error={"code": 429, "message": OPENCODE_PRIVATE_ERROR})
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


def _opencode_summary_stream(model: str) -> Iterator[str]:
    chunk = {
        "id": "chatcmpl-opencode-summary",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": model,
        "choices": [{"index": 0, "delta": {"content": "No summary."}, "finish_reason": "stop"}],
    }
    yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"


def _check_opencode_chat(body: dict) -> tuple[bool, bool]:
    if body["stream"] is not True or body["model"] != OPENCODE_SELECTED_MODEL:
        raise ValueError("expected a streamed request for the selected nondefault model")
    messages = body["messages"]
    last = messages[-1]
    if last["role"] == "tool":
        if last["tool_call_id"] != OPENCODE_CALL_ID or OPENCODE_TOOL_RESULT not in last["content"]:
            raise ValueError("expected the tool result linked to its original call")
        previous = messages[-2]
        if previous["role"] != "assistant":
            raise ValueError("expected the assistant call before its result")
        call = previous["tool_calls"][0]
        if (
            call["id"] != OPENCODE_CALL_ID
            or call["function"]["name"] != OPENCODE_TOOL_NAME
            or json.loads(call["function"]["arguments"]) != {"path": "."}
        ):
            raise ValueError("expected the original assistant call")
        return True, False
    if last["role"] != "user" or not any(
        tool["function"]["name"] == OPENCODE_TOOL_NAME for tool in body["tools"]
    ):
        raise ValueError("expected a user request with the workspace listing tool")
    return False, last["content"] == OPENCODE_FAILURE_PROMPT


@contextmanager
def _opencode_fixture(direct_key: str) -> Iterator[str]:
    """Serve OpenCode gateway responses and record requests and session headers."""
    requests: list[list[str]] = []
    chat_sessions: list[str | None] = []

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

        def _authorized(self) -> bool:
            if self.headers.get("Authorization") != f"Bearer {direct_key}":
                self._json({"error": {"code": 401, "message": "Invalid fixture key"}}, 401)
                return False
            return True

        def do_GET(self) -> None:
            path = urlsplit(self.path).path
            if path == "/__fixture/requests":
                self._json({"requests": requests.copy(), "chat_sessions": chat_sessions.copy()})
                return
            if path != "/inference/v1/models":
                self.send_error(404)
                return
            if not self._authorized():
                return
            requests.append([self.command, path])
            self._json(
                {
                    "object": "list",
                    "data": [
                        {"id": OPENCODE_DEFAULT_MODEL, "object": "model", "type": "chat"},
                        {"id": OPENCODE_SELECTED_MODEL, "object": "model"},
                        {"id": OPENCODE_DEFAULT_MODEL, "object": "model", "type": "chat"},
                        {"id": "fixture/image", "object": "model", "type": "image"},
                    ],
                }
            )

        def do_POST(self) -> None:
            path = urlsplit(self.path).path
            if path != "/inference/openai/v1/chat/completions":
                self.send_error(404)
                return
            if not self._authorized():
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 1_000_000:
                    raise ValueError("invalid request body size")
                body = json.loads(self.rfile.read(size))
                messages = body.get("messages") if isinstance(body, dict) else None
                last = messages[-1] if isinstance(messages, list) and messages else None
                activity = (
                    isinstance(last, dict)
                    and last.get("role") == "user"
                    and isinstance(last.get("content"), str)
                    and last["content"].startswith("<untrusted-session-activity>")
                )
                if not isinstance(body, dict) or not body.get("tools") or activity:
                    model = body.get("model") if isinstance(body, dict) else None
                    if not isinstance(model, str) or not model:
                        raise ValueError("invalid model")
                    self._response(
                        "".join(_opencode_summary_stream(model)).encode(),
                        "text/event-stream",
                    )
                    return
                requests.append([self.command, path])
                tool_result, fail = _check_opencode_chat(body)
            except (KeyError, IndexError, TypeError, ValueError):
                self._json({"error": {"code": 400, "message": "Invalid fixture request"}}, 400)
                return
            chat_sessions.append(self.headers.get("x-opencode-session"))
            self._response(
                "".join(
                    _opencode_stream(body["model"], tool_result=tool_result, fail=fail)
                ).encode(),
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


def _serve_opencode_profile() -> None:
    """Run the real CLI, redirecting only its OpenCode gateway requests to the fixture."""
    from unittest.mock import patch

    import httpx

    fixture = httpx.URL(os.environ[OPENCODE_FIXTURE_URL_ENV])
    if fixture.scheme != "http" or fixture.host != "127.0.0.1" or fixture.port is None:
        raise ValueError("OpenCode fixture must use an explicit loopback HTTP port")
    original_send = httpx.AsyncClient.send

    async def send(client: httpx.AsyncClient, request: httpx.Request, **kwargs) -> httpx.Response:
        if request.url.scheme == "https" and request.url.host == "opencode.ai":
            request.url = request.url.copy_with(
                scheme=fixture.scheme, host=fixture.host, port=fixture.port
            )
        return await original_send(client, request, **kwargs)

    from aodev_server.cli import app

    with patch.object(httpx.AsyncClient, "send", send):
        app(args=sys.argv[2:])


# Test-deployment convention from ``api/conformance/README.md``: a user message
# that starts with this prefix carries the complete plan JSON object.
PLAN_FIXTURE_PREFIX = "/change-plan-fixture "
PLAN_PROPOSER_ID = "plan-proposer"
PLAN_FIXTURE_BACKEND_ID = "plan-fixture"


def _change_plan_fixture_backend():
    """Build the deterministic proposer backend for browser plan review checks.

    The first completion of a turn whose user message starts with
    ``/change-plan-fixture `` calls ``submit_change_plan`` once with the parsed
    object; the completion that carries the tool result finishes the turn with a
    short reply. Every other message gets that reply directly.
    """
    from aodev_core.domain import (
        BackendStatus,
        Capabilities,
        Done,
        TextDelta,
        ToolCall,
        ToolCallChunk,
        ToolMode,
    )

    class ChangePlanFixtureBackend:
        """Deterministic tool-capable backend that proposes stored plans."""

        capabilities = Capabilities(tool_mode=ToolMode.client, stateful=False, reports_usage=False)

        def __init__(self, backend_id: str = PLAN_FIXTURE_BACKEND_ID) -> None:
            self.backend_id = backend_id

        async def stream(self, request):
            last = request.messages[-1] if request.messages else None
            text = last.text if last is not None and last.role == "user" else ""
            if text.startswith(PLAN_FIXTURE_PREFIX):
                arguments = json.loads(text[len(PLAN_FIXTURE_PREFIX) :])
                yield ToolCallChunk(
                    ToolCall(
                        id="plan-fixture-call-1",
                        name="submit_change_plan",
                        arguments=arguments,
                    )
                )
            else:
                yield TextDelta("Plan submitted for review.")
            yield Done(model="plan-fixture-1", finish_reason="stop")

        async def check(self, load: bool = False) -> BackendStatus:
            return BackendStatus(ok=True, detail="change plan fixture backend is ready")

        async def aclose(self) -> None: ...

    return ChangePlanFixtureBackend()


async def _seed_plan_proposer(store, parent: Path) -> None:
    """Provision the authorized global proposer the browser plan checks review."""
    from aodev_core.domain import Agent
    from aodev_core.errors import AgentNotFound

    try:
        await store.get_agent(PLAN_PROPOSER_ID)
    except AgentNotFound:
        await store.create_agent(
            Agent(
                PLAN_PROPOSER_ID,
                "Plan proposer",
                backend_id=PLAN_FIXTURE_BACKEND_ID,
                change_plans_enabled=True,
            )
        )


def _wait_for_server(
    base_url: str, timeout: float = 30.0, *, process: subprocess.Popen | None = None
) -> None:
    """Poll ``/info`` until the server answers or ``timeout`` elapses."""
    info_url = base_url.rstrip("/") + "/info"
    deadline = time.monotonic() + timeout
    last_error: str | None = None
    while time.monotonic() < deadline:
        if process is not None and (status := process.poll()) is not None:
            raise RuntimeError(f"server exited with status {status} before becoming ready")
        try:
            with urlopen(info_url, timeout=2.0) as response:
                if response.status == 200:
                    return
        except (URLError, HTTPError, OSError) as exc:
            last_error = str(exc)
        time.sleep(0.25)
    raise TimeoutError(f"server did not become ready at {info_url}: {last_error}")


def _seed_openspec_fixtures(workspace_root: Path) -> None:
    """Write the documented OpenSpec project directories for conformance."""

    def write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    tasks = (
        "## 1. Implement\n"
        "- [x] First step\n- [x] Second step\n"
        "## Проверка\n"
        "- [ ] Third step\n- Plain note\n"
    )
    for name in ("openspec-fixture", "openspec-fixture-unsupported", "openspec-fixture-no-cli"):
        project = workspace_root / name
        change = project / "openspec" / "changes" / "add-greeting"
        write(
            change / ".openspec.yaml",
            (
                'schema: "spec-driven"\ncreated: "2026-12-09"\n'
                'goal: "Add a greeting"\nskip_specs: false\n'
            ),
        )
        write(change / "proposal.md", "# Proposal\n\nAdd a greeting.\n")
        write(change / "design.md", "# Design\n\nGreet on startup.\n")
        write(change / "tasks.md", tasks)
        write(
            change / "specs" / "greeting" / "spec.md",
            "# greeting\n\n## ADDED Requirements\n\n### Requirement: Greeting\n\nGreet the user.\n",
        )
        for command in ("opsx-apply", "opsx-continue", "opsx-propose"):
            write(
                project / ".opencode" / "commands" / f"{command}.md",
                "---\ndescription: OpenSpec action fixture\n---\nRun the OpenSpec action.\n",
            )
        changes = change.parent
        write(changes / "native-date" / ".openspec.yaml", "created: 2026-12-09\n")
        write(changes / "invalid-date" / ".openspec.yaml", "created: 2026-02-30\n")
        write(changes / "missing-date" / "proposal.md", "# Undated proposal\n")
        archived = changes / "archive" / "2026-12-20-old-change"
        write(archived / ".openspec.yaml", 'schema: "spec-driven"\ncreated: 2026-12-09\n')
        write(archived / "proposal.md", "# Old proposal\n")
        write(archived / "tasks.md", "- [x] Done\n")
        archive = archived.parent
        first = archive / "2026-12-20-add-greeting"
        later = archive / "2026-12-22-add-greeting"
        write(first / ".openspec.yaml", "created: 2026-12-05\n")
        write(first / "proposal.md", "# First greeting proposal\n")
        write(first / "specs" / "greeting" / "spec.md", "# Greeting delta\n")
        write(first / "specs" / "welcome" / "spec.md", "# Welcome delta\n")
        write(
            first / "tasks.md",
            "## 2. Verify greeting\n- [x] Verify\n\n"
            "```md\n## Example\n```\n\n"
            "## 3. Review\n## 3. Repeat review\n",
        )
        write(later / ".openspec.yaml", "created: 2026-12-07\n")
        write(later / "design.md", "# Later greeting design\n")
        write(archive / "2026-12-24-missing-date" / "proposal.md", "# Undated archive\n")


def _seed_task_artifact_archive_fixture(directory: Path) -> None:
    if directory.exists():
        return
    changes = directory / "openspec" / "changes"
    current = changes / "archive-sample"
    current.mkdir(parents=True)
    (current / ".openspec.yaml").write_text("created: 2026-12-10\n")
    (current / "tasks.md").write_text("## 2. Deliver the sample\n- [ ] Verify\n")
    old_archive = changes / "archive" / "2026-01-01-archive-sample"
    old_archive.mkdir(parents=True)
    (old_archive / "tasks.md").write_text("## 2. Old unrelated work\n")


def _serve_authenticated() -> None:
    """Compose the test backend with normal bearer authentication."""
    from contextvars import ContextVar
    from datetime import UTC, datetime

    import uvicorn
    from aodev_core.board_artifacts import ArtifactBatch
    from aodev_core.board_results import BoardWorkFinishReceipt
    from aodev_core.domain import Author, BackendConfig, MemoryInput, MemorySource
    from aodev_core.kanban import BoardRunAdmission, BoardRunLaunch, BoardRunSkillResolver
    from aodev_core.protocols import InferenceBackend
    from aodev_core.runtime import SystemClock, Uuid4IdGenerator
    from aodev_core.task_session_links import TaskLinkSource
    from aodev_server.api.app import create_app
    from aodev_server.config import load_server_settings
    from aodev_server.conformance_backend import (
        ARTIFACT_FIXTURE_DIRECTORY,
        ConformanceBackend,
        PermissiveToolRegistry,
        conformance_integrations,
    )
    from aodev_server.integrations import IntegrationCredentials
    from aodev_server.openspec import ConformanceOpenSpecProbe
    from aodev_server.skill_discovery import build_disk_skill_catalog
    from aodev_store import SqliteMemoryStore, SqliteSessionStore

    port = int(sys.argv[2])
    settings = load_server_settings(
        None, host="127.0.0.1", port=port, token_env="CONFORMANCE_TOKEN"
    )
    data_dir = os.environ.get("AODEV_CONFORMANCE_DATA_DIR")
    temporary_data = None
    if data_dir is None:
        temporary_data = tempfile.TemporaryDirectory(prefix="aodev-conformance-")
        atexit.register(temporary_data.cleanup)
        data_dir = temporary_data.name
    else:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
    workspace_root = None
    openspec_fixtures = os.environ.get("AODEV_CONFORMANCE_OPENSPEC") == "1"
    memory_fixture = os.environ.get("AODEV_CONFORMANCE_MEMORY") == "1"
    if memory_fixture or os.environ.get("AODEV_E2E_PROJECTS") == "1" or openspec_fixtures:
        workspace_root = Path(data_dir) / "workspace"
        workspace_root.mkdir(exist_ok=True)
    artifact_fixture = None
    if openspec_fixtures and workspace_root is not None:
        _seed_openspec_fixtures(workspace_root)
        artifact_fixture = workspace_root / ARTIFACT_FIXTURE_DIRECTORY
        _seed_task_artifact_archive_fixture(artifact_fixture)
    commands_data_dir = None
    if os.environ.get("AODEV_E2E_COMMANDS") == "1":
        commands_data_dir = Path(data_dir)
        template = commands_data_dir / ".opencode" / "commands" / "team" / "review.md"
        template.parent.mkdir(parents=True, exist_ok=True)
        template.write_text(
            "---\ndescription: Review files and concerns.\n---\n🔎 $1 / $2 / $1\n",
            encoding="utf-8",
        )
    tied_board_write = ContextVar("tied_board_write", default=False)

    class FixtureClock(SystemClock):
        def now(self) -> datetime:
            if tied_board_write.get():
                return datetime(2100, 1, 1, tzinfo=UTC)
            return super().now()

    class FixtureStore(SqliteSessionStore):
        async def create_board_run(
            self,
            workspace_id: str,
            project_id: str,
            card_id: str,
            launch: BoardRunLaunch,
            *,
            resolve_skill: BoardRunSkillResolver | None = None,
        ) -> BoardRunAdmission:
            token = tied_board_write.set(launch.launch_id.startswith("board-summary-tie-"))
            try:
                return await super().create_board_run(
                    workspace_id, project_id, card_id, launch, resolve_skill=resolve_skill
                )
            finally:
                tied_board_write.reset(token)

        async def finish_board_work(
            self,
            workspace_id: str,
            project_id: str,
            card_id: str,
            worker_id: str,
            actor: Author,
            request_id: str,
            summary: str,
            *,
            artifacts: ArtifactBatch = (),
            source: TaskLinkSource | None = None,
        ) -> BoardWorkFinishReceipt:
            token = tied_board_write.set(request_id.startswith("board-history-tie-"))
            try:
                return await super().finish_board_work(
                    workspace_id,
                    project_id,
                    card_id,
                    worker_id,
                    actor,
                    request_id,
                    summary,
                    artifacts=artifacts,
                    source=source,
                )
            finally:
                tied_board_write.reset(token)

    store = FixtureStore(Path(data_dir) / "conformance.db", clock=FixtureClock())
    memory = SqliteMemoryStore(Path(data_dir) / "memory.db") if memory_fixture else None
    if memory is not None:
        history_marker = Path(data_dir) / "memory-history-id"
        if not history_marker.exists():
            historical = asyncio.run(
                memory.add(
                    MemoryInput(
                        "conformance historical memory provenance marker",
                        source=MemorySource(
                            agent_id="legacy-agent",
                            session_id="legacy-session",
                            workspace_id="legacy-workspace",
                            project_id="legacy-project",
                            user_id="legacy-user",
                        ),
                    )
                )
            )
            history_marker.write_text(historical.id)
    if memory is not None and os.environ.get("AODEV_CONFORMANCE_MEMORY_SEED") == "1":
        seed_marker = Path(data_dir) / "memory-seed-id"
        if seed_marker.exists():
            seed_id = seed_marker.read_text().strip()
        else:
            seed = asyncio.run(memory.add(MemoryInput("memory restart persistence marker")))
            seed_id = seed.id
            seed_marker.write_text(seed_id)
    backends: dict[str, InferenceBackend] = {"conformance": ConformanceBackend()}
    backend_configs = {"conformance": BackendConfig(id="conformance", kind="stub")}
    if ollama_url := os.environ.get("CONFORMANCE_OLLAMA_FIXTURE_URL"):
        from aodev_server.backends import ollama_factory

        config = BackendConfig(
            id="conformance-ollama",
            kind="ollama",
            params={"base_url": ollama_url, "model": "fixture-default:latest"},
        )
        backend_configs[config.id] = config
        backends[config.id] = ollama_factory(config)
        no_default = BackendConfig(
            id="conformance-ollama-no-default", kind="ollama", params={"base_url": ollama_url}
        )
        backend_configs[no_default.id] = no_default
        backends[no_default.id] = ollama_factory(no_default)
    if reflection_url := os.environ.get("CONFORMANCE_REFLECTION_FIXTURE_URL"):
        from aodev_inference.reflection import ReflectionBackend

        config = BackendConfig(
            id="conformance-reflection",
            kind="reflection",
            params={"model": REFLECTION_DEFAULT_MODEL, "api_key_env": "REFLECTION_API_KEY"},
        )
        backend_configs[config.id] = config
        backends[config.id] = ReflectionBackend(
            backend_id=config.id,
            model=REFLECTION_DEFAULT_MODEL,
            api_key=os.environ.get("REFLECTION_API_KEY"),
            base_url=reflection_url,
        )
    system_config = None
    system_config_sources = None
    managed_config_store = None
    change_plan_settings = None
    if os.environ.get("AODEV_E2E_CHANGE_PLANS") == "1":
        from aodev_server.change_plan_config import ChangePlanSettings

        # Browser review checks need an authorized deterministic proposer: a
        # global Agent opted in to plan submission, the host-managed creation
        # grant, and a tool-capable backend that submits the requested plan.
        workspace_parent = Path(data_dir) / "plan-workspaces"
        workspace_parent.mkdir(parents=True, exist_ok=True)
        asyncio.run(_seed_plan_proposer(store, workspace_parent))
        backends[PLAN_FIXTURE_BACKEND_ID] = _change_plan_fixture_backend()
        backend_configs[PLAN_FIXTURE_BACKEND_ID] = BackendConfig(
            id=PLAN_FIXTURE_BACKEND_ID, kind="stub"
        )
        change_plan_settings = ChangePlanSettings(
            workspace_parent=workspace_parent,
            global_proposer_ids=frozenset({PLAN_PROPOSER_ID}),
        )
    if os.environ.get("CONFORMANCE_CONFIG_WRITE") == "1":
        from aodev_server.managed_config import resolve_and_save_configuration
        from aodev_server.managed_store import ManagedConfigurationStore
        from aodev_server.system_config import (
            build_system_config,
            build_system_config_sources,
        )

        # Mirror a regular server: the file-layer settings are published to
        # the managed TOML at startup so PATCH edits a disposable but real
        # managed revision.
        resolved = resolve_and_save_configuration(
            data_dir=data_dir,
            cli={
                "server.host": settings.host,
                "server.port": settings.port,
                "server.token_env": settings.token_env,
            },
        )
        system_config = build_system_config(resolved)
        system_config_sources = build_system_config_sources(resolved)
        managed_config_store = ManagedConfigurationStore(
            resolved, read_only=False, auth_enabled=settings.auth_enabled
        )
    built_in_roots = ()
    if os.environ.get("AODEV_CONFORMANCE_BUILT_IN_SKILLS") == "1":
        built_in_roots = (Path(ROOT) / "py/packages/server/src/aodev_server/built_in_skills",)
    app = create_app(
        settings=settings,
        built_in_skill_roots=built_in_roots,
        disk_skills_snapshot=(
            build_disk_skill_catalog(None, built_in_roots=built_in_roots)
            if built_in_roots
            else None
        ),
        mcp_enabled=os.environ.get("AODEV_CONFORMANCE_MCP") == "1",
        backends=backends,
        backend_configs=backend_configs,
        store=store,
        turn_store=store,
        tools=PermissiveToolRegistry(artifact_fixture),
        integrations=conformance_integrations(
            store, IntegrationCredentials(Path(data_dir) / "conformance.db.integration-key")
        ),
        change_plan_settings=change_plan_settings,
        configuration_review_enabled=os.environ.get("AODEV_E2E_CHANGE_PLANS") == "1",
        subagent_delegation_enabled=os.environ.get("AODEV_CONFORMANCE_DELEGATION") == "1",
        workspace_root=workspace_root,
        memory_obj=memory,
        memory_tools_enabled=False,
        system_information_enabled=False,
        system_config=system_config,
        system_config_sources=system_config_sources,
        managed_config_store=managed_config_store,
        data_dir=commands_data_dir,
        openspec_probe=ConformanceOpenSpecProbe() if openspec_fixtures else None,
        exec_enabled=openspec_fixtures,
        clock=SystemClock(),
        ids=Uuid4IdGenerator(),
    )
    uvicorn.run(app, host=settings.host, port=port, log_level="warning")
    if temporary_data is not None:
        temporary_data.cleanup()


def main() -> int:
    base_url = os.environ.get("CONFORMANCE_BASE_URL", "http://127.0.0.1:8000/v1")
    address = urlsplit(base_url)
    if address.scheme != "http" or address.hostname != "127.0.0.1" or address.port is None:
        raise ValueError("CONFORMANCE_BASE_URL must use http://127.0.0.1 with an explicit port")
    port = str(address.port)

    env = dict(os.environ)
    env["AODEV_LOG_FILE"] = env.get("AODEV_LOG_FILE", "logs/aodev-conformance.log")
    env["AODEV_LOG_LEVEL"] = env.get("AODEV_LOG_LEVEL", "INFO")

    if env.get("AODEV_CONFORMANCE_OPENROUTER") == "1":
        return _run_openrouter_suite(base_url, port, env)

    if env.get("AODEV_CONFORMANCE_OPENCODE") == "1":
        return _run_opencode_suite(base_url, port, env)

    if env.get("AODEV_CONFORMANCE_CONFIG_SEED") == "1":
        return _run_config_seed_suite(base_url, port, env)

    restart_data = None
    if env.get("AODEV_CONFORMANCE_RESTART_CHECK") == "1":
        env["AODEV_CONFORMANCE_MEMORY"] = "1"
        env["AODEV_CONFORMANCE_MEMORY_SEED"] = "1"
        if "AODEV_CONFORMANCE_DATA_DIR" not in env:
            restart_data = tempfile.TemporaryDirectory(prefix="aodev-memory-restart-")
            env["AODEV_CONFORMANCE_DATA_DIR"] = restart_data.name

    with ExitStack() as stack:
        env.pop("CONFORMANCE_OLLAMA_FIXTURE_URL", None)
        env.pop("CONFORMANCE_REFLECTION_FIXTURE_URL", None)
        if env.get("AODEV_CONFORMANCE_OLLAMA") == "1":
            env["CONFORMANCE_OLLAMA_FIXTURE_URL"] = stack.enter_context(_ollama_fixture())
            if not env.get("CONFORMANCE_TOKEN"):
                env["CONFORMANCE_TOKEN"] = secrets.token_urlsafe()
        if env.get("AODEV_CONFORMANCE_REFLECTION") == "1":
            env["CONFORMANCE_REFLECTION_FIXTURE_URL"] = stack.enter_context(_reflection_fixture())
            if not env.get("REFLECTION_API_KEY"):
                env["REFLECTION_API_KEY"] = "conformance-reflection-key"
            if not env.get("CONFORMANCE_TOKEN"):
                env["CONFORMANCE_TOKEN"] = secrets.token_urlsafe()
            env["CONFORMANCE_CONFIG_WRITE"] = "1"
        try:
            return _run_suite(base_url, port, env)
        finally:
            if restart_data is not None:
                restart_data.cleanup()


def _run_openrouter_suite(base_url: str, port: str, env: dict[str, str]) -> int:
    """Run the OpenRouter checks on a disposable regular server across a restart."""
    from openrouter_conformance_fixture import FIXTURE_URL_ENV, openrouter_fixture

    env = {
        key: value
        for key, value in env.items()
        if not key.startswith("AODEV_") and not key.lower().endswith("_proxy")
    }
    env.update(
        CONFORMANCE_BASE_URL=base_url,
        CONFORMANCE_TOKEN=secrets.token_urlsafe(),
        CONFORMANCE_OPENROUTER_DIRECT_KEY=f"openrouter-fixture-direct-{secrets.token_hex(16)}",
        OPENROUTER_API_KEY=f"openrouter-fixture-env-{secrets.token_hex(16)}",
    )

    with (
        tempfile.TemporaryDirectory(prefix="aodev-openrouter-conformance-") as temp,
        openrouter_fixture(env["CONFORMANCE_OPENROUTER_DIRECT_KEY"]) as fixture_url,
    ):
        data_dir = Path(temp)
        workspace = data_dir / "workspace"
        workspace.mkdir()
        (workspace / "fixture.txt").write_text("OpenRouter conformance fixture\n", encoding="utf-8")
        (data_dir / "aodev.toml").write_text(
            f"[workspace]\nroot = {json.dumps(str(workspace), ensure_ascii=False)}\n\n"
            '[[backends]]\nid = "legacy-stub"\nkind = "stub"\n',
            encoding="utf-8",
        )
        env[FIXTURE_URL_ENV] = fixture_url
        command = [
            "uv",
            "run",
            "python",
            __file__,
            "--serve-openrouter",
            "serve",
            "--data-dir",
            str(data_dir),
            "--log-file",
            str(data_dir / "aodev.log"),
            "--host",
            "127.0.0.1",
            "--port",
            port,
            "--token-env",
            "CONFORMANCE_TOKEN",
        ]
        test_file = "api/conformance/tests/test_openrouter_backend.py"
        for phase in ("legacy", "restarted"):
            phase_env = {**env, "CONFORMANCE_OPENROUTER_PHASE": phase}
            server = subprocess.Popen(command, cwd=ROOT, env=phase_env)
            try:
                _wait_for_server(base_url, process=server)
                result = subprocess.run(
                    ["uv", "run", "--package", "aodev-conformance", "pytest", test_file],
                    cwd=ROOT,
                    env=phase_env,
                )
                if result.returncode != 0:
                    return result.returncode
            finally:
                _stop_server(server)
    return 0


def _run_opencode_suite(base_url: str, port: str, env: dict[str, str]) -> int:
    """Run the OpenCode checks on a disposable regular server across a restart."""
    env = {
        key: value
        for key, value in env.items()
        if not key.startswith("AODEV_") and not key.lower().endswith("_proxy")
    }
    env.update(
        CONFORMANCE_BASE_URL=base_url,
        CONFORMANCE_TOKEN=secrets.token_urlsafe(),
        CONFORMANCE_OPENCODE_DIRECT_KEY=f"opencode-fixture-direct-{secrets.token_hex(16)}",
        OPENCODE_API_KEY=f"opencode-fixture-env-{secrets.token_hex(16)}",
    )

    with (
        tempfile.TemporaryDirectory(prefix="aodev-opencode-conformance-") as temp,
        _opencode_fixture(env["CONFORMANCE_OPENCODE_DIRECT_KEY"]) as fixture_url,
    ):
        data_dir = Path(temp)
        workspace = data_dir / "workspace"
        workspace.mkdir()
        (workspace / "fixture.txt").write_text("OpenCode conformance fixture\n", encoding="utf-8")
        (data_dir / "aodev.toml").write_text(
            f"[workspace]\nroot = {json.dumps(str(workspace), ensure_ascii=False)}\n\n"
            '[[backends]]\nid = "legacy-stub"\nkind = "stub"\n',
            encoding="utf-8",
        )
        env[OPENCODE_FIXTURE_URL_ENV] = fixture_url
        command = [
            "uv",
            "run",
            "python",
            __file__,
            "--serve-opencode",
            "serve",
            "--data-dir",
            str(data_dir),
            "--log-file",
            str(data_dir / "aodev.log"),
            "--host",
            "127.0.0.1",
            "--port",
            port,
            "--token-env",
            "CONFORMANCE_TOKEN",
        ]
        test_file = "api/conformance/tests/test_opencode_backend.py"
        for phase in ("legacy", "restarted"):
            phase_env = {**env, "CONFORMANCE_OPENCODE_PHASE": phase}
            server = subprocess.Popen(command, cwd=ROOT, env=phase_env)
            try:
                _wait_for_server(base_url, process=server)
                result = subprocess.run(
                    ["uv", "run", "--package", "aodev-conformance", "pytest", test_file],
                    cwd=ROOT,
                    env=phase_env,
                )
                if result.returncode != 0:
                    return result.returncode
            finally:
                _stop_server(server)
    return 0


CONFIG_SEED_PHASE_ENV = "CONFORMANCE_CONFIG_SEED_PHASE"

# Managed-file fixture for the tolerate-and-seed checks. It represents every
# registered backend kind but ``openrouter`` (the disabled ``reflection-off``
# entry represents Reflection), so startup must seed exactly one disabled
# ``openrouter`` entry. The remaining content is opaque: one entry with an
# unregistered kind, one known-kind entry with an unrecognized option, and
# unknown configuration outside the backend array.
CONFIG_SEED_FIXTURE = """\
# Managed by aodev. This file is rewritten automatically; manual edits may be lost.

[future_section]
opaque_key = "opaque-section-value"

[server]
future_option = "opaque-server-value"

[[backends]]
id = "quantum-future"
kind = "quantum"
model = "q-1000"

[[backends]]
id = "ollama-future"
kind = "ollama"
base_url = "http://localhost:21434"
future_knob = "opaque-knob-value"

[[backends]]
id = "reflection-off"
kind = "reflection"
enabled = false
"""


def _run_config_seed_suite(base_url: str, port: str, env: dict[str, str]) -> int:
    """Run the tolerate-and-seed checks on a disposable regular server.

    Starts regular ``aodev serve`` over a data directory whose managed file is
    the fixture below, runs the gated HTTP checks, then restarts the server
    against the same data directory and runs them again for the restarted
    phase. Startup and restart are orchestrated here, outside the HTTP-only
    tests; raw preservation of the opaque fixture values on disk is verified in
    the Python server tests.
    """
    env = {
        key: value
        for key, value in env.items()
        if not key.startswith("AODEV_") and not key.lower().endswith("_proxy")
    }
    env.update(
        CONFORMANCE_BASE_URL=base_url,
        CONFORMANCE_TOKEN=secrets.token_urlsafe(),
        CONFORMANCE_CONFIG_WRITE="1",
    )

    with tempfile.TemporaryDirectory(prefix="aodev-config-seed-") as temp:
        data_dir = Path(temp)
        (data_dir / "aodev.toml").write_text(CONFIG_SEED_FIXTURE, encoding="utf-8")
        command = [
            "uv",
            "run",
            "aodev",
            "serve",
            "--data-dir",
            str(data_dir),
            "--log-file",
            str(data_dir / "aodev.log"),
            "--host",
            "127.0.0.1",
            "--port",
            port,
            "--token-env",
            "CONFORMANCE_TOKEN",
        ]
        test_file = "api/conformance/tests/test_system_configuration.py"
        for phase in ("started", "restarted"):
            phase_env = {**env, CONFIG_SEED_PHASE_ENV: phase}
            server = subprocess.Popen(command, cwd=ROOT, env=phase_env)
            try:
                _wait_for_server(base_url, process=server)
                print(f"conformance-py: config-seed phase {phase!r} at {base_url}", flush=True)
                result = subprocess.run(
                    [
                        "uv",
                        "run",
                        "--package",
                        "aodev-conformance",
                        "pytest",
                        test_file,
                        "-k",
                        "system_config_fixture",
                    ],
                    cwd=ROOT,
                    env=phase_env,
                )
                if result.returncode != 0:
                    return result.returncode
            finally:
                _stop_server(server)
    return 0


def _run_suite(base_url: str, port: str, env: dict[str, str]) -> int:
    # The bundled fixture always exposes the deterministic conformance backend
    # as ``conformance``; enable the scripted Review and Debate cases against it by default.
    env.setdefault("CONFORMANCE_REVIEW_BACKEND_ID", "conformance")
    env.setdefault("CONFORMANCE_DEBATE_BACKEND_ID", "conformance")
    if env.get("CONFORMANCE_TOKEN"):
        env.setdefault("CONFORMANCE_BOARD_SUMMARY_TIES", "1")
        env.setdefault("CONFORMANCE_BOARD_HISTORY_TIES", "1")
        command = ["python", __file__, "--serve-authenticated", port]
    else:
        command = [
            "aodev",
            "serve",
            "--conformance",
            "--host",
            "127.0.0.1",
            "--port",
            port,
            "--log-file",
            env["AODEV_LOG_FILE"],
            "--log-level",
            env["AODEV_LOG_LEVEL"],
        ]
    server_command = ["uv", "run", *command]
    server = subprocess.Popen(
        server_command,
        cwd=ROOT,
        env=env,
    )

    try:
        _wait_for_server(base_url)
        print(f"conformance-py: server ready at {base_url}", flush=True)

        tests = ["api/conformance"]
        if env.get("AODEV_CONFORMANCE_MEMORY") == "1":
            tests = ["api/conformance/tests/test_memory.py"]
        result = subprocess.run(
            ["uv", "run", "--package", "aodev-conformance", "pytest", *tests],
            cwd=ROOT,
            env={
                **env,
                "CONFORMANCE_BASE_URL": base_url,
                "CONFORMANCE_REQUIRE_MEMORY_PERMISSIONS_V2": "1",
            },
        )
        if result.returncode != 0 or env.get("AODEV_CONFORMANCE_RESTART_CHECK") != "1":
            return result.returncode

        _stop_server(server)
        server = subprocess.Popen(server_command, cwd=ROOT, env=env)
        _wait_for_server(base_url)
        data_dir = env["AODEV_CONFORMANCE_DATA_DIR"]
        seed_id = (Path(data_dir) / "memory-seed-id").read_text().strip()
        token = env["CONFORMANCE_TOKEN"]
        entry_url = f"{base_url.rstrip('/')}/memory/entries/{seed_id}?mode=all"
        request = Request(entry_url, headers={"Authorization": f"Bearer {token}"})
        with urlopen(request, timeout=5) as response:
            entry = json.load(response)
        stats_request = Request(
            f"{base_url.rstrip('/')}/memory/stats",
            headers={"Authorization": f"Bearer {token}"},
        )
        with urlopen(stats_request, timeout=5) as response:
            stats = json.load(response)
        if entry["text"] != "memory restart persistence marker" or stats["total_entries"] < 1:
            raise AssertionError("Memory entry or statistics did not survive server restart")
        print("conformance-py: Memory entry and statistics survived restart", flush=True)
        return result.returncode
    finally:
        print("conformance-py: shutting down server", flush=True)
        _stop_server(server)


def _stop_server(server: subprocess.Popen) -> None:
    if server.poll() is not None:
        return
    server.send_signal(signal.SIGTERM)
    try:
        server.wait(timeout=15)
    except subprocess.TimeoutExpired:
        server.kill()
        server.wait(timeout=5)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve-authenticated"]:
        _serve_authenticated()
    elif sys.argv[1:2] == ["--serve-openrouter"]:
        from openrouter_conformance_fixture import serve_openrouter_profile

        serve_openrouter_profile()
    elif sys.argv[1:2] == ["--serve-opencode"]:
        _serve_opencode_profile()
    else:
        sys.exit(main())
