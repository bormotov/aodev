"""Bounded Exa Search and Contents tools."""

from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import httpx
from aodev_core.domain import ToolCall, ToolResult, ToolSpec
from aodev_core.error_reporting import report_server_error
from aodev_core.errors import ToolExecutionError

from aodev_server.tools import ToolArgumentError, checked_arguments

_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_RESULTS = 10
_MAX_URLS = 10
_MAX_TEXT_CHARS = 20_000
_TIMEOUT = httpx.Timeout(15.0, connect=5.0)


class ExaTool:
    """Base class that makes credential-bearing requests without redirects."""

    operation = ""

    def __init__(self, endpoint: str, api_key: str) -> None:
        self._endpoint = endpoint.rstrip("/")
        self._api_key = api_key

    async def _post(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(
                timeout=_TIMEOUT, follow_redirects=False, trust_env=False
            ) as client:
                async with client.stream(
                    "POST",
                    f"{self._endpoint}/{self.operation}",
                    headers={"x-api-key": self._api_key},
                    json=payload,
                ) as response:
                    if response.is_redirect:
                        raise self._failure(
                            "Exa redirected the request; redirects are disabled.",
                            kind="redirect",
                            status=response.status_code,
                        )
                    if response.status_code in (401, 403):
                        raise self._failure(
                            "Exa rejected the configured API key.",
                            kind="rejected",
                            status=response.status_code,
                        )
                    if response.status_code == 429:
                        raise self._failure(
                            "Exa rate limit reached. Try again later.",
                            kind="rate_limited",
                            status=response.status_code,
                        )
                    if response.status_code >= 500:
                        raise self._failure(
                            "Exa is temporarily unavailable.",
                            kind="unavailable",
                            status=response.status_code,
                        )
                    if response.status_code >= 400:
                        raise self._failure(
                            "Exa rejected the request.",
                            kind="rejected",
                            status=response.status_code,
                        )
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(data) + len(chunk) > _MAX_RESPONSE_BYTES:
                            raise self._failure(
                                "Exa response exceeded the size limit.",
                                kind="bad_response",
                            )
                        data.extend(chunk)
        except httpx.TimeoutException as exc:
            raise self._failure("Exa request timed out.", kind="timeout") from exc
        except httpx.HTTPError as exc:
            raise self._failure("Exa could not be reached.", kind="unavailable") from exc
        try:
            result = json.loads(data)
        except (ValueError, RecursionError) as exc:
            raise self._failure("Exa returned an invalid response.", kind="bad_response") from exc
        if not isinstance(result, dict):
            raise self._failure("Exa returned an invalid response.", kind="bad_response")
        return result

    def _failure(
        self,
        detail: str,
        *,
        kind: str,
        status: int | None = None,
    ) -> ToolExecutionError:
        report_server_error(
            "integration",
            f"exa_{self.operation}",
            kind=kind,
            status=status,
            diagnostic=detail,
        )
        return ToolExecutionError(detail)

    @staticmethod
    def _result(call: ToolCall, payload: object) -> ToolResult:
        return ToolResult(call.id, json.dumps(payload, ensure_ascii=False, separators=(",", ":")))


class ExaSearchTool(ExaTool):
    operation = "search"
    spec = ToolSpec(
        name="exa_search",
        description="Search the web with Exa and return source titles, URLs, and highlights.",
        parameters={
            "type": "object",
            "properties": {
                "query": {"type": "string", "minLength": 1, "maxLength": 2000},
                "limit": {"type": "integer", "minimum": 1, "maximum": _MAX_RESULTS},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "query", "limit")
        query = arguments.get("query")
        limit = arguments.get("limit", 5)
        if not isinstance(query, str) or not query.strip() or len(query) > 2000:
            raise ToolArgumentError(
                "exa_search requires a non-empty query of at most 2000 characters"
            )
        if type(limit) is not int or not 1 <= limit <= _MAX_RESULTS:
            raise ToolArgumentError(f"exa_search limit must be an integer from 1 to {_MAX_RESULTS}")
        response = await self._post(
            {"query": query, "numResults": limit, "contents": {"highlights": True}}
        )
        rows = response.get("results")
        if not isinstance(rows, list):
            raise ToolExecutionError("Exa returned an invalid response.")
        results = []
        for row in rows[:limit]:
            if not isinstance(row, dict) or not isinstance(row.get("url"), str):
                continue
            item: dict[str, Any] = {"url": row["url"]}
            if isinstance(row.get("title"), str):
                item["title"] = row["title"][:1000]
            highlights = row.get("highlights")
            if isinstance(highlights, list):
                item["highlights"] = [x[:4000] for x in highlights if isinstance(x, str)][:5]
            results.append(item)
        return self._result(call, {"results": results})


class ExaContentsTool(ExaTool):
    operation = "contents"
    spec = ToolSpec(
        name="exa_contents",
        description="Extract bounded page text from known HTTP or HTTPS URLs with Exa.",
        parameters={
            "type": "object",
            "properties": {
                "urls": {
                    "type": "array",
                    "minItems": 1,
                    "maxItems": _MAX_URLS,
                    "items": {"type": "string", "maxLength": 2048},
                }
            },
            "required": ["urls"],
            "additionalProperties": False,
        },
    )

    async def invoke(self, call: ToolCall) -> ToolResult:
        arguments = checked_arguments(call, "urls")
        urls = arguments.get("urls")
        if (
            not isinstance(urls, list)
            or not 1 <= len(urls) <= _MAX_URLS
            or any(
                not isinstance(url, str)
                or len(url) > 2048
                or not (url.startswith("https://") or url.startswith("http://"))
                or any(char.isspace() or ord(char) < 32 for char in url)
                for url in urls
            )
        ):
            raise ToolArgumentError("exa_contents requires 1 to 10 valid HTTP(S) URLs")
        response = await self._post({"urls": urls, "text": True})
        rows = response.get("results")
        if not isinstance(rows, list):
            raise ToolExecutionError("Exa returned an invalid response.")
        pages: list[dict[str, Any]] = []
        for row in rows[: len(urls)]:
            if not isinstance(row, dict) or not isinstance(row.get("url"), str):
                continue
            page: dict[str, Any] = {"url": row["url"]}
            if isinstance(row.get("title"), str):
                page["title"] = row["title"][:1000]
            if isinstance(row.get("text"), str):
                page["text"] = row["text"][:_MAX_TEXT_CHARS]
            elif isinstance(row.get("error"), str):
                page["error"] = "Exa could not extract this page."
            pages.append(page)
        returned = {page["url"] for page in pages}
        for url in urls:
            if url not in returned:
                pages.append({"url": url, "error": "Exa could not extract this page."})
        return self._result(call, {"results": pages})
