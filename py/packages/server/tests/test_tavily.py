import asyncio
import gzip
import json

import httpx
import pytest
import pytest_asyncio
from aodev_core import error_reporting
from aodev_core.domain import ToolCall
from aodev_core.errors import ToolExecutionError
from aodev_server import tavily
from aodev_server.integrations import BUILTIN_INTEGRATIONS
from aodev_server.tools import ToolArgumentError
from loguru import logger

pytestmark = pytest.mark.asyncio
_ASYNC_CLIENT = httpx.AsyncClient
_ENDPOINT = "https://tavily.test/base"
_KEY = "tvly-fake-secret"


@pytest.fixture
def transport(monkeypatch):
    def install(handler):
        requests = []

        async def handle(request):
            requests.append(request)
            response = handler(request)
            return await response if asyncio.iscoroutine(response) else response

        def client(**kwargs):
            assert kwargs["follow_redirects"] is False
            assert kwargs["trust_env"] is False
            return _ASYNC_CLIENT(transport=httpx.MockTransport(handle), **kwargs)

        monkeypatch.setattr(tavily.httpx, "AsyncClient", client)
        return requests

    return install


@pytest.fixture
def reports(monkeypatch):
    records = []
    monkeypatch.setattr(error_reporting, "_reported", True)
    sink = logger.add(lambda message: records.append(message.record["message"]), level="ERROR")
    try:
        yield records
    finally:
        logger.remove(sink)


class Probe(tavily.TavilyTool):
    operation = "probe"

    async def run(self):
        async with self._client() as client:
            _, data = await self._request(client, "POST", "probe", payload={"question": "test"})
        return self._result(
            ToolCall("call-1", "tavily_probe", {}), {"text": self._safe_text(data["text"], 100)}
        )


async def test_catalog_registers_tavily_next_to_exa_with_local_and_model_names():
    definitions = {entry.id: entry for entry in BUILTIN_INTEGRATIONS}
    assert set(definitions) == {"exa", "tavily", "linear"}
    assert (definitions["exa"].name, definitions["exa"].default_endpoint) == (
        "Exa",
        "https://api.exa.ai",
    )
    definition = definitions["tavily"]
    assert (definition.name, definition.default_endpoint) == ("Tavily", "https://api.tavily.com")

    tools = definition.tools(definition.default_endpoint, _KEY)
    assert [entry.operation_key for entry in tools] == ["search", "extract", "research"]
    assert [entry.tool.spec.name for entry in tools] == [
        "tavily_search",
        "tavily_extract",
        "tavily_research",
    ]
    assert [type(entry.tool) for entry in tools] == [
        tavily.TavilySearchTool,
        tavily.TavilyExtractTool,
        tavily.TavilyResearchTool,
    ]


async def test_transport_auth_timeouts_and_echoed_key(transport, reports):
    def handle(request):
        assert request.url == f"{_ENDPOINT}/probe"
        assert request.method == "POST"
        assert request.headers["authorization"] == f"Bearer {_KEY}"
        assert request.extensions["timeout"] == {
            "connect": 5.0,
            "read": 15.0,
            "write": 15.0,
            "pool": 15.0,
        }
        assert json.loads(request.content) == {"question": "test"}
        return httpx.Response(200, json={"text": f"Echo {_KEY}", "internal": _KEY})

    requests = transport(handle)
    result = await Probe(f"{_ENDPOINT}/", _KEY).run()
    assert json.loads(result.content) == {"text": "Echo [redacted]"}
    assert len(requests) == 1
    assert not reports


@pytest.mark.parametrize(
    ("status", "kind", "detail"),
    [
        (307, "redirect", "redirected"),
        (400, "rejected", "rejected the request"),
        (401, "rejected", "rejected the configured API key"),
        (429, "rate_limited", "rate limit"),
        (432, "usage_limited", "usage limit"),
        (433, "usage_limited", "usage limit"),
        (434, "unavailable", "temporarily unavailable"),
        (503, "unavailable", "temporarily unavailable"),
    ],
)
async def test_transport_errors_are_safe_and_make_one_request(
    transport, reports, status, kind, detail
):
    requests = transport(
        lambda _: httpx.Response(
            status, text=f"Upstream body {_KEY}", headers={"location": "https://elsewhere.test"}
        )
    )

    with pytest.raises(ToolExecutionError, match=detail) as failure:
        await Probe(_ENDPOINT, _KEY).run()
    assert error_reporting.error_already_reported(failure.value)
    error_reporting.report_server_error("tool", "invoke", error=failure.value)
    assert len(requests) == len(reports) == 1
    assert (
        f"operation=tavily_probe error=ToolExecutionError kind={kind} status={status}" in reports[0]
    )
    assert detail in failure.value.explanation
    for text in (str(failure.value), failure.value.explanation, reports[0]):
        assert _KEY not in text
        assert "Upstream body" not in text
        assert "elsewhere.test" not in text


@pytest.mark.parametrize(
    ("content", "headers", "detail"),
    [
        (b"not JSON", {}, "invalid response"),
        (b"[]", {}, "invalid response"),
        (b"bad gzip", {"Content-Encoding": "gzip"}, "invalid response"),
        (
            gzip.compress(b"x" * (2 * 1024 * 1024 + 1)),
            {"Content-Encoding": "gzip"},
            "exceeded the size limit",
        ),
    ],
)
async def test_invalid_or_oversized_decoded_body(transport, reports, content, headers, detail):
    transport(lambda _: httpx.Response(200, stream=httpx.ByteStream(content), headers=headers))
    with pytest.raises(RuntimeError, match=detail):
        await Probe(_ENDPOINT, _KEY).run()
    assert len(reports) == 1
    assert "kind=bad_response" in reports[0]


@pytest.mark.parametrize(
    ("exception", "kind"),
    [(httpx.ReadTimeout, "timeout"), (httpx.ConnectError, "unavailable")],
)
async def test_transport_exceptions_hide_native_diagnostics(transport, reports, exception, kind):
    def handle(request):
        raise exception(f"Private diagnostics {_KEY}", request=request)

    transport(handle)
    with pytest.raises(RuntimeError) as failure:
        await Probe(_ENDPOINT, _KEY).run()
    assert len(reports) == 1
    assert f"kind={kind}" in reports[0]
    for text in (str(failure.value), reports[0]):
        assert _KEY not in text
        assert "Private diagnostics" not in text


async def test_transport_propagates_cancellation(transport, reports):
    started = asyncio.Event()

    async def handle(_request):
        started.set()
        await asyncio.Future()

    requests = transport(handle)
    task = asyncio.create_task(Probe(_ENDPOINT, _KEY).run())
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert len(requests) == 1
    assert not reports


@pytest.mark.parametrize(("arguments", "limit"), [({"limit": 1}, 1), ({}, 5)])
async def test_search_request_and_bounded_sources(transport, arguments, limit):
    def handle(request):
        assert request.url == f"{_ENDPOINT}/search"
        assert json.loads(request.content) == {
            "query": "current research",
            "max_results": limit,
            "search_depth": "basic",
            "auto_parameters": False,
            "include_answer": False,
            "include_raw_content": False,
        }
        return httpx.Response(
            200,
            json={
                "results": [
                    {
                        "url": f"https://science.test/page-{index}",
                        "title": "T" * 1_100,
                        "content": _KEY + "é" * 4_100,
                        "raw_content": "private extra field",
                    }
                    for index in range(7)
                ],
            },
        )

    transport(handle)
    tool = tavily.TavilySearchTool(_ENDPOINT, _KEY)
    result = await tool.invoke(
        ToolCall("s1", "tavily_search", {"query": "current research", **arguments})
    )
    assert result.tool_call_id == "s1"
    assert json.loads(result.content) == {
        "results": [
            {
                "url": f"https://science.test/page-{index}",
                "title": "T" * 1_000,
                "content": "[redacted]" + "é" * (4_000 - len("[redacted]")),
            }
            for index in range(limit)
        ],
    }


async def test_empty_search(transport):
    transport(lambda _: httpx.Response(200, json={"results": []}))
    tool = tavily.TavilySearchTool(_ENDPOINT, _KEY)
    result = await tool.invoke(ToolCall("s2", "tavily_search", {"query": "no results"}))
    assert json.loads(result.content) == {"results": []}


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"query": "  "},
        {"query": "a" * 2_001},
        {"query": "q", "limit": True},
        {"query": "q", "limit": 1.5},
        {"query": "q", "limit": 0},
        {"query": "q", "limit": 11},
        {"query": "q", "limit": None},
        {"query": "q", "extra": True},
    ],
)
async def test_search_rejects_invalid_arguments_locally(transport, arguments):
    requests = transport(lambda _: pytest.fail("Invalid arguments must not make a request"))
    tool = tavily.TavilySearchTool(_ENDPOINT, _KEY)
    with pytest.raises(ToolArgumentError):
        await tool.invoke(ToolCall("s3", "tavily_search", arguments))
    assert not requests


@pytest.mark.parametrize("all_failed", [False, True])
async def test_extract_returns_successes_and_safe_per_url_failures(transport, all_failed):
    urls = ["https://good.test", "http://bad.test/page"]

    def handle(request):
        assert request.url == f"{_ENDPOINT}/extract"
        assert json.loads(request.content) == {
            "urls": urls,
            "extract_depth": "basic",
            "format": "text",
        }
        return httpx.Response(
            200,
            json={
                "results": (
                    [] if all_failed else [{"url": f"{urls[0]}/", "raw_content": "é" * 20_100}]
                ),
                "failed_results": [
                    {"url": url, "error": f"Private provider details {_KEY}"}
                    for url in (urls if all_failed else urls[1:])
                ],
            },
        )

    transport(handle)
    tool = tavily.TavilyExtractTool(_ENDPOINT, _KEY)
    result = await tool.invoke(ToolCall("e1", "tavily_extract", {"urls": urls}))
    assert json.loads(result.content) == {
        "results": [] if all_failed else [{"url": f"{urls[0]}/", "text": "é" * 20_000}],
        "failed_results": [
            {"url": url, "error": "Tavily could not extract this page."}
            for url in (urls if all_failed else urls[1:])
        ],
    }


@pytest.mark.parametrize(
    "urls",
    [
        [],
        ["https://example.test"] * 11,
        "https://example.test",
        ["https://"],
        ["https:///no-host"],
        ["file:///example"],
        ["/relative"],
        ["https://name:secret@example.test"],
        ["https://example.test:invalid"],
        ["https://example.test/white space"],
        ["https://example.test/" + "a" * 2_048],
    ],
)
async def test_extract_rejects_invalid_urls_locally(transport, urls):
    requests = transport(lambda _: pytest.fail("Invalid URLs must not make a request"))
    tool = tavily.TavilyExtractTool(_ENDPOINT, _KEY)
    with pytest.raises(ToolArgumentError):
        await tool.invoke(ToolCall("e2", "tavily_extract", {"urls": urls}))
    assert not requests


@pytest.mark.parametrize(
    ("tool_type", "arguments", "payload"),
    [
        (tavily.TavilySearchTool, {"query": "q"}, {"results": {}}),
        (
            tavily.TavilyExtractTool,
            {"urls": ["https://example.test"]},
            {"results": [], "failed_results": "wrong type"},
        ),
    ],
)
async def test_tools_reject_invalid_result_envelopes(
    transport, reports, tool_type, arguments, payload
):
    transport(lambda _: httpx.Response(200, json=payload))
    tool = tool_type(_ENDPOINT, _KEY)
    with pytest.raises(RuntimeError, match="invalid response"):
        await tool.invoke(ToolCall("call", tool.spec.name, arguments))
    assert len(reports) == 1


_RESEARCH_ID = "123e4567-e89b-12d3-a456-426614174111"
_RESEARCH_CALL = ToolCall("r1", "tavily_research", {"input": "Compare the latest evidence"})


@pytest_asyncio.fixture(loop_scope="function")
async def research_clock(monkeypatch):
    loop = asyncio.get_running_loop()
    real_time = loop.time
    elapsed = 0.0
    delays = []

    async def sleep(delay):
        nonlocal elapsed
        delays.append(delay)
        elapsed += delay
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    monkeypatch.setattr(loop, "time", lambda: real_time() + elapsed)
    monkeypatch.setattr(tavily, "sleep", sleep)
    return delays


async def test_research_polls_single_task_and_returns_bounded_report(
    transport, research_clock, reports
):
    responses = iter(
        [
            httpx.Response(201, json={"request_id": _RESEARCH_ID, "status": "pending"}),
            httpx.Response(202, json={"request_id": _RESEARCH_ID, "status": "in_progress"}),
            httpx.Response(
                200,
                json={
                    "request_id": _RESEARCH_ID,
                    "status": "completed",
                    "content": f"Report [1] {_KEY}\n" + "é" * 20_000,
                    "sources": [
                        {
                            "url": f"https://research.test/{index}",
                            "title": "Study" if index == 0 else "T" * 1_001,
                            "favicon": "private extra field",
                        }
                        for index in range(51)
                    ],
                },
            ),
        ]
    )
    requests = transport(lambda _: next(responses))
    tool = tavily.TavilyResearchTool(_ENDPOINT, _KEY)

    result = await tool.invoke(_RESEARCH_CALL)

    assert result.tool_call_id == "r1"
    assert [request.method for request in requests] == ["POST", "GET", "GET"]
    assert requests[0].url == f"{_ENDPOINT}/research"
    assert json.loads(requests[0].content) == {
        "input": "Compare the latest evidence",
        "stream": False,
        "model": "auto",
        "output_length": "short",
        "citation_format": "numbered",
    }
    for poll in requests[1:]:
        assert poll.url == f"{_ENDPOINT}/research/{_RESEARCH_ID}"
        assert poll.content == b""
        assert poll.headers["authorization"] == f"Bearer {_KEY}"
    assert research_clock == [5, 5]
    data = json.loads(result.content)
    assert data["content"].startswith("Report [1] [redacted]\n")
    assert len(data["content"]) == 20_000
    assert data["truncated"] is True
    assert data["sources"] == [
        {"url": f"https://research.test/{index}", "title": "Study" if index == 0 else "T" * 1_000}
        for index in range(50)
    ]
    assert not reports


@pytest.mark.parametrize(
    "arguments",
    [{}, {"input": "  "}, {"input": 12}, {"input": "a" * 4_001}, {"input": "q", "stream": True}],
)
async def test_research_rejects_invalid_arguments_locally(transport, arguments):
    requests = transport(lambda _: pytest.fail("Invalid arguments must not make a request"))
    tool = tavily.TavilyResearchTool(_ENDPOINT, _KEY)
    with pytest.raises(ToolArgumentError):
        await tool.invoke(ToolCall("r2", "tavily_research", arguments))
    assert not requests


@pytest.mark.parametrize("request_id", ["../usage", "https://elsewhere.test", None, _KEY])
async def test_research_refuses_invalid_or_sensitive_request_ids(transport, reports, request_id):
    requests = transport(lambda _: httpx.Response(201, json={"request_id": request_id}))
    tool = tavily.TavilyResearchTool(_ENDPOINT, _KEY)
    with pytest.raises(RuntimeError, match="invalid response"):
        await tool.invoke(_RESEARCH_CALL)
    assert [request.method for request in requests] == ["POST"]
    assert len(reports) == 1
    assert _KEY not in reports[0]


@pytest.mark.parametrize(
    ("status", "body", "detail"),
    [
        (200, {"status": "failed", "error": f"Private provider details {_KEY}"}, "research failed"),
        (202, {"status": "completed"}, "invalid response"),
        (202, {"status": "in_progress", "request_id": "different"}, "invalid response"),
        (200, {"status": "completed", "content": {}, "sources": []}, "invalid response"),
        (200, {"status": "completed", "content": "text", "sources": {}}, "invalid response"),
        (404, {"detail": f"Private provider details {_KEY}"}, "rejected the request"),
    ],
)
async def test_research_failures_stop_polling_without_resubmission(
    transport, research_clock, reports, status, body, detail
):
    def handle(request):
        if request.method == "POST":
            return httpx.Response(201, json={"request_id": _RESEARCH_ID})
        return httpx.Response(status, json={"request_id": _RESEARCH_ID, **body})

    requests = transport(handle)
    tool = tavily.TavilyResearchTool(_ENDPOINT, _KEY)
    with pytest.raises(RuntimeError, match=detail) as failure:
        await tool.invoke(_RESEARCH_CALL)
    assert [request.method for request in requests] == ["POST", "GET"]
    assert research_clock == [5]
    assert len(reports) == 1
    for text in (str(failure.value), reports[0]):
        assert "Private provider details" not in text
        assert _KEY not in text


async def test_research_deadline_stops_pending_polls(transport, research_clock, reports):
    def handle(request):
        if request.method == "POST":
            return httpx.Response(201, json={"request_id": _RESEARCH_ID})
        return httpx.Response(202, json={"request_id": _RESEARCH_ID, "status": "in_progress"})

    requests = transport(handle)
    tool = tavily.TavilyResearchTool(_ENDPOINT, _KEY)
    with pytest.raises(RuntimeError, match="research timed out"):
        await tool.invoke(_RESEARCH_CALL)
    assert sum(research_clock) == 300
    assert [request.method for request in requests] == ["POST"] + ["GET"] * 59
    assert len(reports) == 1
    assert "kind=timeout" in reports[0]


@pytest.mark.parametrize("cancel_method", ["POST", "GET"])
async def test_research_cancellation_stops_requests(
    transport, research_clock, reports, cancel_method
):
    started = asyncio.Event()

    async def handle(request):
        if request.method == cancel_method:
            started.set()
            await asyncio.Future()
        return httpx.Response(201, json={"request_id": _RESEARCH_ID})

    requests = transport(handle)
    tool = tavily.TavilyResearchTool(_ENDPOINT, _KEY)
    task = asyncio.create_task(tool.invoke(_RESEARCH_CALL))
    try:
        await asyncio.wait_for(started.wait(), timeout=10)
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert [request.method for request in requests] == (
        ["POST"] if cancel_method == "POST" else ["POST", "GET"]
    )
    assert not reports
