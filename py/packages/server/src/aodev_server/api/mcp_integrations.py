"""HTTP operator routes for MCP connection configuration."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from aodev_core.errors import SkillConflict, SkillNotFound
from aodev_store.mcp import McpRecordInUse, McpRecordNotFound, McpRevisionConflict
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from aodev_server.api.models.mcp_integration_create import McpIntegrationCreate
from aodev_server.api.models.mcp_integration_patch import McpIntegrationPatch
from aodev_server.integrations import CredentialUnavailable, IntegrationValidationError
from aodev_server.mcp.client import AuthorizationRequired
from aodev_server.mcp.oauth import InvalidOAuthState, OAuthDenied
from aodev_server.mcp.service import McpIntegrationService


class McpRoutes:
    def __init__(
        self, service: McpIntegrationService, json_response: Callable, problem_response: Callable
    ) -> None:
        self.service = service
        self.json = json_response
        self.problem = problem_response

    def routes(self) -> list[Route]:
        def endpoint(handler: Callable[[Request], Awaitable[Response]]):
            async def invoke(request: Request) -> Response:
                try:
                    return await handler(request)
                except (ValidationError, IntegrationValidationError, SkillNotFound, SkillConflict):
                    status, code, message = 400, "validation_error", "Invalid MCP configuration"
                except InvalidOAuthState:
                    status, code, message = 400, "mcp_invalid_oauth_state", "Invalid OAuth state"
                except (AuthorizationRequired, OAuthDenied, TimeoutError):
                    status, code, message = 400, "validation_error", "MCP authorization failed"
                except McpRecordNotFound:
                    status, code, message = (
                        404,
                        "mcp_integration_not_found",
                        "MCP connection not found",
                    )
                except McpRecordInUse:
                    status, code, message = (
                        409,
                        "mcp_integration_in_use",
                        "MCP connection is referenced",
                    )
                except McpRevisionConflict:
                    status, code, message = (
                        409,
                        "mcp_revision_conflict",
                        "MCP configuration changed",
                    )
                except CredentialUnavailable:
                    status, code, message = (
                        503,
                        "integration_credential_unavailable",
                        "Credential storage unavailable",
                    )
                return self.problem(
                    request,
                    status=status,
                    code=code,
                    title=message,
                    detail=message,
                    typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
                )

            return invoke

        root = "/v1/mcp-integrations"
        detail = root + "/{integration_id}"
        return [
            Route(root, endpoint(self.list), methods=["GET"]),
            Route(root, endpoint(self.create), methods=["POST"]),
            Route(detail, endpoint(self.get), methods=["GET"]),
            Route(detail, endpoint(self.patch), methods=["PATCH"]),
            Route(detail, endpoint(self.delete), methods=["DELETE"]),
            Route(detail + "/tools", endpoint(self.tools), methods=["GET"]),
            Route(detail + "/test", endpoint(self.probe), methods=["POST"]),
            Route(detail + "/refresh", endpoint(self.probe), methods=["POST"]),
            Route(detail + "/authorization", endpoint(self.authorize), methods=["POST"]),
            Route(detail + "/authorization", endpoint(self.disconnect), methods=["DELETE"]),
            Route(detail + "/authorization/callback", endpoint(self.callback), methods=["GET"]),
        ]

    async def list(self, request: Request) -> Response:
        return self.json(request, await self.service.list(), headers={"cache-control": "no-store"})

    async def create(self, request: Request) -> Response:
        fields = McpIntegrationCreate.model_validate_json(await request.body(), strict=True)
        entry = await self.service.create(fields.model_dump(mode="json", exclude_unset=True))
        return self.json(
            request,
            entry,
            status=201,
            headers={
                "cache-control": "no-store",
                "location": f"/v1/mcp-integrations/{entry['id']}",
            },
        )

    async def get(self, request: Request) -> Response:
        return self.json(
            request,
            await self.service.get(request.path_params["integration_id"]),
            headers={"cache-control": "no-store"},
        )

    async def patch(self, request: Request) -> Response:
        fields = McpIntegrationPatch.model_validate_json(await request.body(), strict=True)
        entry = await self.service.patch(
            request.path_params["integration_id"],
            fields.model_dump(mode="json", exclude_unset=True),
        )
        return self.json(request, entry, headers={"cache-control": "no-store"})

    async def delete(self, request: Request) -> Response:
        await self.service.delete(request.path_params["integration_id"])
        return Response(status_code=204)

    async def tools(self, request: Request) -> Response:
        return self.json(
            request,
            await self.service.tools(request.path_params["integration_id"]),
            headers={"cache-control": "no-store"},
        )

    async def probe(self, request: Request) -> Response:
        if await request.body():
            raise IntegrationValidationError("body")
        return self.json(
            request,
            await self.service.probe(request.path_params["integration_id"]),
            headers={"cache-control": "no-store"},
        )

    async def authorize(self, request: Request) -> Response:
        if await request.body():
            raise IntegrationValidationError("body")
        record = await self.service.store.get_mcp_integration(request.path_params["integration_id"])
        callback = str(request.url).split("?", 1)[0] + "/callback"
        receipt = await self.service.oauth.begin(record, "local-operator", callback)
        return self.json(request, receipt, headers={"cache-control": "no-store"})

    async def disconnect(self, request: Request) -> Response:
        return self.json(
            request,
            await self.service.disconnect(request.path_params["integration_id"]),
            headers={"cache-control": "no-store"},
        )

    async def callback(self, request: Request) -> Response:
        params = request.query_params
        if any(len(params.getlist(key)) > 1 for key in ("state", "code", "error")):
            raise InvalidOAuthState()
        await self.service.oauth.finish(
            request.path_params["integration_id"],
            str(request.url).split("?", 1)[0],
            params.get("state", ""),
            params.get("code"),
            params.get("error"),
        )
        return Response(
            status_code=200, headers={"cache-control": "no-store", "referrer-policy": "no-referrer"}
        )
