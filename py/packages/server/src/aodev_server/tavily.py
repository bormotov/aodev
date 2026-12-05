"""Bounded HTTP tools for Tavily."""

from __future__ import annotations

import json
import re
from asyncio import sleep, timeout
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

import httpx
from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import ToolExecutionError

from aodev_server.tools import ToolArgumentError, checked_arguments

_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)
_MAX_QUERY_CHARS = 2_000
_DEFAULT_RESULTS = 5
_MAX_RESULTS = 10
_MAX_URLS = 10
_MAX_URL_CHARS = 2_048
_MAX_TITLE_CHARS = 1_000
_MAX_EXCERPT_CHARS = 4_000
_MAX_PAGE_CHARS = 20_000
_MAX_RESEARCH_INPUT_CHARS = 4_000
_MAX_REPORT_CHARS = 20_000
_MAX_REPORT_SOURCES = 50
_RESEARCH_TIMEOUT_SECONDS = 300
_RESEARCH_POLL_SECONDS = 5
_REQUEST_ID = re.compile(r"[a-zA-Z0-9_-]{1,128}")

_HTTP_FAILURES = {
    401: ("rejected", "Tavily rejected the configured API key."),
    403: ("rejected", "Tavily rejected the configured API key."),
    429: ("rate_limited", "Tavily rate limit reached."),
    432: ("usage_limited", "Tavily usage limit reached."),
    433: ("usage_limited", "Tavily usage limit reached."),
    434: ("unavailable", "Tavily is temporarily unavailable."),
}


def _required_text(value: object, name: str, limit: int) -> str:
    message = f"{name} must be nonblank text of at most {limit} characters"
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ToolArgumentError(message)
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        raise ToolArgumentError(message) from None
    return value


def _valid_url(value: object) -> bool:
    if (
        not isinstance(value, str)
        or len(value) > _MAX_URL_CHARS
        or "\\" in value
        or any(
            char.isspace() or ord(char) < 32 or ord(char) == 127 or 0xD800 <= ord(char) <= 0xDFFF
            for char in value
        )
    ):
        return False
    try:
        url = urlsplit(value)
        return (
            url.scheme in {"http", "https"}
            and bool(url.hostname)
            and url.username is None
            and (url.port is None or url.port > 0)
        )
    except ValueError:
        return False


class TavilyTool:
    operation: str

    def __init__(self, endpoint: str, api_key: str) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._api_key = api_key

    def _client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            headers={"Authorization": f"Bearer {self._api_key}"},
            timeout=_TIMEOUT,
            follow_redirects=False,
            trust_env=False,
        )

    async def _request(
        self,
        client: httpx.AsyncClient,
        method: str,
        path: str,
        *,
        payload: Mapping[str, Any] | None = None,
        expected: tuple[int, ...] = (200,),
    ) -> tuple[int, dict[str, Any]]:
        try:
            async with client.stream(method, f"{self._endpoint}/{path}", json=payload) as response:
                status = response.status_code
                if status not in expected:
                    if response.is_redirect:
                        kind, detail = "redirect", "Tavily redirected the request."
                    elif status >= 500:
                        kind, detail = "unavailable", "Tavily is temporarily unavailable."
                    elif status >= 400:
                        kind, detail = _HTTP_FAILURES.get(
                            status, ("rejected", "Tavily rejected the request.")
                        )
                    else:
                        raise self._invalid_response(status=status)
                    raise self._failure(detail, kind=kind, status=status)
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    if len(data) + len(chunk) > _MAX_RESPONSE_BYTES:
                        raise self._failure(
                            "Tavily response exceeded the size limit.",
                            kind="bad_response",
                            status=status,
                        )
                    data.extend(chunk)
        except httpx.TimeoutException:
            raise self._failure("Tavily request timed out.", kind="timeout") from None
        except httpx.DecodingError:
            raise self._invalid_response() from None
        except httpx.HTTPError:
            raise self._failure("Tavily could not be reached.", kind="unavailable") from None

        try:
            result = json.loads(data)
        except (ValueError, RecursionError):
            raise self._invalid_response(status=status) from None
        if not isinstance(result, dict):
            raise self._invalid_response(status=status)
        return status, result

    def _failure(self, detail: str, *, kind: str, status: int | None = None) -> ToolExecutionError:
        error = ToolExecutionError(detail)
        report_server_error(
            "integration",
            f"tavily_{self.operation}",
            error=error,
            kind=kind,
            status=status,
            diagnostic=detail,
        )
        return error

    def _invalid_response(self, *, status: int | None = None) -> ToolExecutionError:
        return self._failure(
            "Tavily returned an invalid response.", kind="bad_response", status=status
        )

    def _safe_text(self, value: str, limit: int) -> str:
        if self._api_key:
            value = value.replace(self._api_key, "[redacted]")
        return value[:limit].encode("utf-8", errors="replace").decode("utf-8")

    def _rows(self, response: dict[str, Any], field: str) -> list[Any]:
        rows = response.get(field)
        if not isinstance(rows, list):
            raise self._invalid_response()
        return rows

    def _source_url(self, row: object) -> str | None:
        if not isinstance(row, dict) or not _valid_url(url := row.get("url")):
            return None
        return self._safe_text(url, _MAX_URL_CHARS)

    def _source(self, row: dict[str, Any], url: str) -> dict[str, str]:
        source = {"url": url}
        if isinstance(title := row.get("title"), str):
            source["title"] = self._safe_text(title, _MAX_TITLE_CHARS)
        return source

    @staticmethod
    def _result(call: ToolCall, payload: object) -> ToolResult:
        return ToolResult(call.id, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


class TavilySearchTool(TavilyTool):
    operation = "search"
    spec = ToolSpec(
        name="tavily_search",
        description="Search the web with Tavily and return source URLs, titles and excerpts.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": _MAX_QUERY_CHARS},
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": _MAX_RESULTS,
                    "default": _DEFAULT_RESULTS,
                },
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "query", "limit")
        query = _required_text(arguments.get("query"), "tavily_search query", _MAX_QUERY_CHARS)
        limit = arguments.get("limit", _DEFAULT_RESULTS)
        if type(limit) is not int or not 1 <= limit <= _MAX_RESULTS:
            raise ToolArgumentError(
                f"tavily_search limit must be an integer from 1 to {_MAX_RESULTS}"
            )

        async with self._client() as client:
            _, response = await self._request(
                client,
                "POST",
                self.operation,
                payload={
                    "query": query,
                    "max_results": limit,
                    "search_depth": "basic",
                    "auto_parameters": False,
                    "include_answer": False,
                    "include_raw_content": False,
                },
            )
        results = []
        for row in self._rows(response, "results")[:limit]:
            if (url := self._source_url(row)) is None:
                continue
            source = self._source(row, url)
            if isinstance(content := row.get("content"), str):
                source["content"] = self._safe_text(content, _MAX_EXCERPT_CHARS)
            results.append(source)
        return self._result(call, {"results": results})


class TavilyExtractTool(TavilyTool):
    operation = "extract"
    spec = ToolSpec(
        name="tavily_extract",
        description="Read bounded plain text from known HTTP or HTTPS URLs with Tavily.",
        parameters={
            "type": "object",
            "properties": {
                "urls": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": _MAX_URLS,
                    "items": {"type": "string", "maxLength": _MAX_URL_CHARS},
                },
            },
            "required": ["urls"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        urls = checked_arguments(call, "urls").get("urls")
        if (
            not isinstance(urls, list)
            or not 1 <= len(urls) <= _MAX_URLS
            or not all(_valid_url(url) for url in urls)
        ):
            raise ToolArgumentError(f"tavily_extract requires 1 to {_MAX_URLS} valid HTTP(S) URLs")

        async with self._client() as client:
            _, response = await self._request(
                client,
                "POST",
                self.operation,
                payload={"urls": urls, "extract_depth": "basic", "format": "text"},
            )
        results = []
        for row in self._rows(response, "results")[: len(urls)]:
            url = self._source_url(row)
            if url is not None and isinstance(content := row.get("raw_content"), str):
                results.append({"url": url, "text": self._safe_text(content, _MAX_PAGE_CHARS)})
        failed_results = [
            {"url": url, "error": "Tavily could not extract this page."}
            for row in self._rows(response, "failed_results")[: len(urls)]
            if (url := self._source_url(row)) is not None
        ]
        return self._result(call, {"results": results, "failed_results": failed_results})


class TavilyResearchTool(TavilyTool):
    operation = "research"
    spec = ToolSpec(
        name="tavily_research",
        description="Research a question with Tavily and return a cited report and source URLs.",
        parameters={
            "type": "object",
            "properties": {
                "input": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": _MAX_RESEARCH_INPUT_CHARS,
                },
            },
            "required": ["input"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        question = _required_text(
            checked_arguments(call, "input").get("input"),
            "tavily_research input",
            _MAX_RESEARCH_INPUT_CHARS,
        )
        try:
            async with timeout(_RESEARCH_TIMEOUT_SECONDS), self._client() as client:
                response = await self._research(client, question)
                return self._report_result(call, response)
        except TimeoutError:
            raise self._failure("Tavily research timed out.", kind="timeout") from None

    async def _research(self, client: httpx.AsyncClient, question: str) -> dict[str, Any]:
        _, queued = await self._request(
            client,
            "POST",
            self.operation,
            payload={
                "input": question,
                "stream": False,
                "model": "auto",
                "output_length": "short",
                "citation_format": "numbered",
            },
            expected=(201,),
        )
        request_id = queued.get("request_id")
        if (
            not isinstance(request_id, str)
            or not _REQUEST_ID.fullmatch(request_id)
            or (self._api_key and self._api_key in request_id)
        ):
            raise self._invalid_response(status=201)

        while True:
            await sleep(_RESEARCH_POLL_SECONDS)
            status, response = await self._request(
                client, "GET", f"research/{request_id}", expected=(200, 202)
            )
            if response.get("request_id") != request_id:
                raise self._invalid_response(status=status)

            state = response.get("status")
            if status == 202 and state in ("pending", "in_progress"):
                continue
            if status == 200 and state == "completed":
                return response
            if status == 200 and state == "failed":
                raise self._failure(
                    "Tavily research failed.", kind="research_failed", status=status
                )
            raise self._invalid_response(status=status)

    def _report_result(self, call: ToolCall, response: dict[str, Any]) -> ToolResult:
        content = response.get("content")
        if not isinstance(content, str) or not content.strip():
            raise self._invalid_response(status=200)

        report = self._safe_text(content, _MAX_REPORT_CHARS + 1)
        sources = [
            self._source(row, url)
            for row in self._rows(response, "sources")[:_MAX_REPORT_SOURCES]
            if (url := self._source_url(row)) is not None
        ]
        return self._result(
            call,
            {
                "content": report[:_MAX_REPORT_CHARS],
                "truncated": len(report) > _MAX_REPORT_CHARS,
                "sources": sources,
            },
        )
