import json

import httpx
import pytest
from aodev_core.domain import ToolCall
from aodev_core.errors import ToolExecutionError
from aodev_server import exa
from aodev_server.integrations import BUILTIN_INTEGRATIONS
from aodev_server.tools import ToolArgumentError

pytestmark = pytest.mark.asyncio
_ASYNC_CLIENT = httpx.AsyncClient


async def test_exa_is_registered_with_the_documented_default_and_tool_names():
    definition = next(entry for entry in BUILTIN_INTEGRATIONS if entry.id == "exa")
    assert (definition.name, definition.default_endpoint) == ("Exa", "https://api.exa.ai")
    tools = definition.tools(definition.default_endpoint, "key")
    assert [entry.operation_key for entry in tools] == ["search", "contents"]
    assert [entry.tool.spec.name for entry in tools] == [
        "exa_search",
        "exa_contents",
    ]


def install_transport(monkeypatch, handler):
    requests = []

    def transport(**kwargs):
        requests.append(kwargs)
        kwargs.pop("transport", None)
        return _ASYNC_CLIENT(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(exa.httpx, "AsyncClient", transport)
    return requests


async def test_search_request_auth_mapping_and_redirects(monkeypatch):
    def handle(request):
        assert request.url == "https://exa.test/base/search"
        assert request.headers["x-api-key"] == "secret-value"
        assert request.headers["content-type"] == "application/json"
        assert json.loads(request.content) == {
            "query": "climate research",
            "numResults": 2,
            "contents": {"highlights": True},
        }
        return httpx.Response(
            200,
            json={
                "results": [
                    {"title": "Paper", "url": "https://paper.test", "highlights": ["Finding"]},
                    {"url": "https://second.test"},
                    {"url": "https://third.test"},
                ]
            },
        )

    requests = install_transport(monkeypatch, handle)
    tool = exa.ExaSearchTool("https://exa.test/base/", "secret-value")
    result = await tool.invoke(
        ToolCall("1", "exa_search", {"query": "climate research", "limit": 2})
    )
    assert json.loads(result.content) == {
        "results": [
            {"url": "https://paper.test", "title": "Paper", "highlights": ["Finding"]},
            {"url": "https://second.test"},
        ]
    }
    assert requests[0]["follow_redirects"] is False

    def redirect(_request):
        return httpx.Response(307, headers={"location": "https://elsewhere.test"})

    install_transport(monkeypatch, redirect)
    with pytest.raises(RuntimeError, match="redirects are disabled"):
        await tool.invoke(ToolCall("2", "exa_search", {"query": "query"}))


async def test_contents_partial_failures_and_url_validation(monkeypatch):
    def handle(request):
        assert request.url.path == "/contents"
        assert json.loads(request.content) == {
            "urls": ["https://good.test", "https://bad.test"],
            "text": True,
        }
        return httpx.Response(
            200,
            json={
                "results": [
                    {"url": "https://good.test", "title": "Good", "text": "Body"},
                    {"url": "https://bad.test", "error": "private provider body"},
                ]
            },
        )

    install_transport(monkeypatch, handle)
    tool = exa.ExaContentsTool("https://exa.test", "key")
    result = await tool.invoke(
        ToolCall("1", "exa_contents", {"urls": ["https://good.test", "https://bad.test"]})
    )
    assert json.loads(result.content) == {
        "results": [
            {"url": "https://good.test", "title": "Good", "text": "Body"},
            {"url": "https://bad.test", "error": "Exa could not extract this page."},
        ]
    }
    assert "private provider body" not in result.content
    with pytest.raises(ToolArgumentError):
        await tool.invoke(ToolCall("2", "exa_contents", {"urls": ["file:///etc/passwd"]}))


@pytest.mark.parametrize(
    ("status", "message"),
    [
        (401, "rejected the configured API key"),
        (429, "rate limit reached"),
        (503, "temporarily unavailable"),
        (400, "rejected the request"),
    ],
)
async def test_safe_provider_errors(monkeypatch, status, message):
    install_transport(
        monkeypatch,
        lambda _request: httpx.Response(status, text="contains-secret-and-upstream-details"),
    )
    tool = exa.ExaSearchTool("https://exa.test", "very-secret")
    with pytest.raises(ToolExecutionError, match=message) as error:
        await tool.invoke(ToolCall("1", "exa_search", {"query": "query"}))
    assert "very-secret" not in str(error.value)
    assert "upstream-details" not in str(error.value)
    assert error.value.explanation == str(error.value)


async def test_malformed_timeout_and_response_size_fail_safely(monkeypatch):
    install_transport(monkeypatch, lambda _request: httpx.Response(200, text="not-json"))
    tool = exa.ExaSearchTool("https://exa.test", "key")
    with pytest.raises(RuntimeError, match="invalid response"):
        await tool.invoke(ToolCall("1", "exa_search", {"query": "query"}))

    async def timeout(_request):
        raise httpx.ReadTimeout("private details")

    install_transport(monkeypatch, timeout)
    with pytest.raises(RuntimeError, match="timed out") as error:
        await tool.invoke(ToolCall("2", "exa_search", {"query": "query"}))
    assert "private details" not in str(error.value)

    install_transport(
        monkeypatch,
        lambda _request: httpx.Response(200, content=b"x" * (exa._MAX_RESPONSE_BYTES + 1)),
    )
    with pytest.raises(RuntimeError, match="size limit"):
        await tool.invoke(ToolCall("3", "exa_search", {"query": "query"}))


async def test_empty_search_and_argument_bounds(monkeypatch):
    install_transport(monkeypatch, lambda _request: httpx.Response(200, json={"results": []}))
    tool = exa.ExaSearchTool("https://exa.test", "key")
    result = await tool.invoke(ToolCall("1", "exa_search", {"query": "empty"}))
    assert json.loads(result.content) == {"results": []}
    with pytest.raises(ToolArgumentError):
        await tool.invoke(ToolCall("2", "exa_search", {"query": "x", "limit": 11}))
