"""HTTP API application: Starlette routes, middleware, problem responses.

The contract (``api/openapi.yaml``) is the source of truth; this module only
routes and translates between the contract and the domain layer. Generated
pydantic DTOs live in ``aodev_server.api.models`` and explicit mappers in
``aodev_server.api.mappers``.
"""

from __future__ import annotations

import asyncio
import hmac
import json
import re
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from datetime import date, timedelta
from functools import wraps
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version
from pathlib import Path
from typing import Any

from aodev_core.agent_roles import AgentRoleSettings, AgentSettingValues
from aodev_core.authors import local_human_author
from aodev_core.board_artifacts import BoardArtifactStore
from aodev_core.board_edits import BoardEditStore
from aodev_core.board_relations import (
    BoardDependencyBlocked,
    BoardDependencyCycle,
    BoardRelationStore,
)
from aodev_core.board_results import BoardWorkStore
from aodev_core.catalog_order import CatalogCursorNotFound, name_page
from aodev_core.change_plans import ChangePlanStatus
from aodev_core.command_history import (
    BoardSessionEvent,
    CommandHistoryStore,
    CommandResult,
    CommandSessionEvent,
    TurnAdmissionStore,
)
from aodev_core.debate import DebateContinuation
from aodev_core.delegation import DelegationExecutor, DelegationSettings
from aodev_core.domain import (
    Agent,
    AgentConfig,
    AssistantMessage,
    Author,
    BackendConfig,
    MemoryAudience,
    MemoryContext,
    MemoryMode,
    MemoryOrigin,
    MemoryPermission,
    MemoryQuery,
    MemoryRecord,
    MemoryScopeKind,
    MemoryWriteMethod,
    Message,
    Project,
    Session,
    SessionAgentMemberConfig,
    SessionSummary,
    Skill,
    SkillContext,
    SkillFile,
    SkillProvenance,
    TextPart,
    ToolCall,
    Turn,
    UserMessage,
)
from aodev_core.domain import (
    MemoryScope as CoreMemoryScope,
)
from aodev_core.error_reporting import (
    enable_server_error_reporting,
    report_server_error,
    server_error_context,
)
from aodev_core.errors import (
    AgentArchived,
    AgentNameConflict,
    AgentNotFound,
    BackendError,
    BackendErrorKind,
    MemoryNotFound,
    MemoryReadOnly,
    ParticipantReferenceError,
    ProjectInUse,
    ProjectNameConflict,
    ProjectNotFound,
    ProjectWorkspaceMismatch,
    RoleArchived,
    RoleNotFound,
    SessionBranchError,
    SessionBusy,
    SessionConflict,
    SessionNotFound,
    SkillConflict,
    SkillNameConflict,
    SkillNotFound,
    StorageError,
    ToolApprovalDecisionConflict,
)
from aodev_core.kanban import (
    BoardCardNotFound,
    BoardColumnNotFound,
    BoardCreationConflict,
    BoardDebateConflict,
    BoardDebateNotFound,
    BoardMoveConflict,
    BoardRequestedSkill,
    BoardResultNotFound,
    BoardReviewCommentConflict,
    BoardReviewCommentNotFound,
    BoardRunConflict,
    BoardRunLaunch,
    BoardRunSkillUnavailable,
    BoardSessionLaunch,
    BoardSessionLaunchStore,
    BoardSessionState,
    BoardSessionStateStore,
    BoardTaskType,
    BoardTaskTypeConflict,
    BoardUnavailable,
    BoardWorkerConflict,
    BoardWorkRequestConflict,
    ProjectBoardDebateStore,
    ProjectBoardReviewStore,
    ProjectBoardRunStore,
    ProjectBoardStore,
    recent_board_sessions,
)
from aodev_core.memory import (
    DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    MemoryService,
    MemoryWriteContext,
)
from aodev_core.mentions import mention_name_is_valid
from aodev_core.openspec import OpenSpecProbe, OpenSpecSessionEvent
from aodev_core.protocols import (
    AgentRoleStore,
    AgentStore,
    BackendErrorHistoryStore,
    BackendModelCatalog,
    ChangePlanStore,
    DocumentationSource,
    InterruptionStore,
    ManagedSkillStore,
    Memory,
    MemorySaveStore,
    ProjectManagementStore,
    ResolveSkillAttachments,
    SessionStore,
    ToolApprovalStore,
    ToolRegistry,
    TurnStore,
    UserInputStore,
)
from aodev_core.repetition import DEFAULT_MIN_FRAGMENT_LENGTH, DEFAULT_REPEAT_COUNT
from aodev_core.scenario_runs import ScenarioValidationError
from aodev_core.session_panel import SessionPanel, SessionPanelStore
from aodev_core.skill_refs import SkillRef, managed_skill_paths
from aodev_core.task_session_links import (
    CardAddress,
    TaskChatProjectMismatch,
    TaskChatRequest,
    TaskChatRequestConflict,
    TaskLinkSource,
    TaskSessionLink,
    TaskSessionLinkStore,
)
from aodev_core.tool_approvals import ArtifactApprovalStore
from aodev_core.user_input import UserInputPhase, parse_user_input_submission
from aodev_store import InMemorySessionStore, SqliteMemoryStore, SqliteSessionStore, StubMemory
from aodev_store.mcp import McpRecordNotFound
from loguru import logger
from pydantic import BaseModel, ValidationError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    Response,
    StreamingResponse,
)
from starlette.routing import Match, Route

from aodev_server.agent_defaults import AgentDefaultsCatalog, AgentDefaultsUnavailable
from aodev_server.agent_role_settings import (
    SkillSettingKeys,
    capture_turn_role_settings,
    legacy_agent_settings,
    legacy_patch_settings,
    migrate_role_settings,
    role_index,
)
from aodev_server.api.agent_roles import (
    LEGACY_FIELDS,
    ROLE_ERRORS,
    RoleRoutes,
    agent_configuration,
    apply_settings,
    validate_executor_leaves,
)
from aodev_server.api.agent_roles import (
    dump as dump_role_dto,
)
from aodev_server.api.board_work import (
    card_work_sessions,
    history_result_payload,
    project_worker_links,
    result_preview_payload,
    worker_payload,
)
from aodev_server.api.change_plans import (
    configuration_plan_detail,
    plan_detail,
    plan_metadata,
)
from aodev_server.api.mappers import (
    agent_to_dto,
    info_dto,
    message_to_dto,
    problem_dto,
    project_to_dto,
    scenario_progress_to_dto,
    session_to_json,
    tool_approval_request_to_json,
    turn_to_dto,
    user_input_request_to_json,
)
from aodev_server.api.mcp_integrations import McpRoutes
from aodev_server.api.models import command_invocation as command_invocation_models
from aodev_server.api.models import event as event_models
from aodev_server.api.models import inventory as inventory_models
from aodev_server.api.models import session as session_models
from aodev_server.api.models import session_create as session_create_models
from aodev_server.api.models import session_event as session_event_models
from aodev_server.api.models.agent_create import AgentCreate
from aodev_server.api.models.agent_create import MemoryTool as CreateMemoryTool
from aodev_server.api.models.agent_patch import AgentPatch
from aodev_server.api.models.agent_patch import MemoryTool as PatchMemoryTool
from aodev_server.api.models.backend_model_catalog import (
    BackendModelCatalog as BackendModelCatalogDto,
)
from aodev_server.api.models.debate_continue import DebateContinue
from aodev_server.api.models.disk_skill import DiskSkill as DiskSkillDto
from aodev_server.api.models.integration import Integration as IntegrationDto
from aodev_server.api.models.integration_patch import IntegrationPatch
from aodev_server.api.models.memory_entry import MemoryEntry
from aodev_server.api.models.memory_entry_create_v2 import MemoryEntryCreateV2
from aodev_server.api.models.memory_entry_page import MemoryEntryPage
from aodev_server.api.models.memory_entry_patch_v2 import MemoryEntryPatchV2
from aodev_server.api.models.memory_search_results import MemorySearchResults
from aodev_server.api.models.memory_stats import MemoryStats
from aodev_server.api.models.openspec_archive import OpenSpecArchive
from aodev_server.api.models.openspec_change_detail import OpenSpecChangeDetail
from aodev_server.api.models.openspec_reference_resolution import OpenSpecReferenceResolution
from aodev_server.api.models.openspec_state import OpenSpecState
from aodev_server.api.models.project_board_card_create import ProjectBoardCardCreate
from aodev_server.api.models.project_board_card_patch import ProjectBoardCardPatch
from aodev_server.api.models.project_board_card_run_create import (
    ProjectBoardCardRunCreate,
    ProjectBoardCardRunCreate1,
)
from aodev_server.api.models.project_board_card_run_create_v2 import (
    ProjectBoardCardRunCreateV2,
    ProjectBoardCardRunCreateV21,
)
from aodev_server.api.models.project_board_card_run_v2 import ProjectBoardCardRunV2
from aodev_server.api.models.project_board_column_patch import ProjectBoardColumnPatch
from aodev_server.api.models.project_board_finish_input import ProjectBoardFinishInput
from aodev_server.api.models.project_board_openspec_tasks import ProjectBoardOpenSpecTasks
from aodev_server.api.models.project_board_run_skills import ProjectBoardRunSkills
from aodev_server.api.models.project_board_take_input import ProjectBoardTakeInput
from aodev_server.api.models.project_create import ProjectCreate
from aodev_server.api.models.project_patch import ProjectPatch
from aodev_server.api.models.review_thread import ReviewThread as ReviewThreadDto
from aodev_server.api.models.session_branch_input import SessionBranchInput
from aodev_server.api.models.skill_create import SkillCreate
from aodev_server.api.models.skill_install_confirm import SkillInstallConfirm
from aodev_server.api.models.skill_install_preview import (
    SkillInstallPreview as SkillInstallPreviewDto,
)
from aodev_server.api.models.skill_install_preview_create import SkillInstallPreviewCreate
from aodev_server.api.models.skill_install_result import SkillInstallResult as SkillInstallResultDto
from aodev_server.api.models.skill_install_targets import (
    SkillInstallSystemOption,
    SkillInstallTargets,
    SkillInstallWorkspaceOption,
)
from aodev_server.api.models.skill_patch import SkillPatch
from aodev_server.api.models.system_config import SystemConfig
from aodev_server.api.models.system_config_sources import SystemConfigSources
from aodev_server.api.models.take_into_chat_admission_v2 import TakeIntoChatAdmissionV2
from aodev_server.api.models.take_into_chat_input import TakeIntoChatInput
from aodev_server.api.models.tool_approval_answer import ToolApprovalAnswer
from aodev_server.api.page_cursor import ScopedPageCursor
from aodev_server.api.skill_attachments import (
    InvalidSkillAttachment,
    attachment_path,
    replace_managed_attachments,
    resolve_skill_attachments,
)
from aodev_server.api.skill_catalog import catalog_page, discover_catalog_skills
from aodev_server.board_artifacts import (
    BoardArtifactReader,
    ResolvedArtifact,
    artifact_preview_payload,
)
from aodev_server.board_relations_view import (
    blocked_payload,
    card_relations,
    cycle_payload,
    relation_preview_payload,
)
from aodev_server.change_plan_config import ChangePlanSettings
from aodev_server.change_plan_service import ChangePlanService
from aodev_server.change_plans import ChangePlan
from aodev_server.command_templates import discover_command_templates
from aodev_server.composition import backend_model_bindings, inline_agent_config
from aodev_server.config import ServerSettings, _is_loopback
from aodev_server.config_snapshot import ConfigSnapshot
from aodev_server.config_validation import ConfigOptionError
from aodev_server.errors import ConfigError
from aodev_server.integrations import (
    CombinedIntegrationProvider,
    CredentialUnavailable,
    IntegrationCredentials,
    IntegrationNotFound,
    IntegrationService,
    IntegrationValidationError,
    IntegrationView,
)
from aodev_server.kanban_tools import board_card_payload, board_payload, board_task_types
from aodev_server.local_token import TokenError, read_token
from aodev_server.managed_config import ManagedRevisionConflict
from aodev_server.managed_store import ManagedConfigurationStore
from aodev_server.mcp.service import McpIntegrationService
from aodev_server.openspec import (
    OpenSpecArchiveAmbiguous,
    OpenSpecChangeNotFound,
    OpenSpecChangeObserver,
    OpenSpecCliUnavailable,
    OpenSpecError,
    OpenSpecFileNotFound,
    OpenSpecReader,
    OpenSpecSectionAmbiguous,
    OpenSpecSectionNotFound,
    OpenSpecUnavailable,
    OpenSpecVersionUnsupported,
    action_payloads,
    eligible_openspec,
    is_openspec_reference_name,
)
from aodev_server.projects import (
    project_workspace_roots,
    resolve_project_directory,
    resolve_project_workspace_roots,
    session_skill_context,
)
from aodev_server.runtime.session_commands import (
    CommandInput,
    SessionCommands,
    UnknownCommand,
    classify_session_input,
)
from aodev_server.runtime.turn_runner import TurnRunner
from aodev_server.skill_discovery import (
    DiskSkillMetadata,
    discover_built_in_skills,
    discover_context_skills,
    publish_workspace_catalog_entry,
    resolve_skill_context,
)
from aodev_server.skill_installation.bundle import load_skill_bundle
from aodev_server.skill_installation.github import (
    GitHubSkillSource,
    InvalidSkillSource,
    SkillSourceTimeout,
    SkillSourceUnavailable,
    UnsupportedSkillLink,
)
from aodev_server.skill_installation.previews import (
    DestinationChanged,
    DestinationReview,
    InstallPreview,
    InstallTarget,
    NameMatch,
    PreviewConflict,
    PreviewGone,
    PreviewLimitExceeded,
    PreviewNotFound,
    PreviewRegistry,
)
from aodev_server.skill_installation.workspace_destination import (
    WorkspaceSkillDestination,
    recover_workspace_publications,
    workspace_install_eligible,
)
from aodev_server.system_config import project_config_changes, project_pending_config
from aodev_server.system_tools import SystemInformationFactory

_OPAQUE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_CHANGE_PLAN_EVENT_TYPES = {
    ChangePlanStatus.PENDING_REVIEW: "change_plan.submitted",
    ChangePlanStatus.APPLIED: "change_plan.applied",
    ChangePlanStatus.DECLINED: "change_plan.declined",
}


def _request_id(request: Request) -> str:
    existing = getattr(request.state, "aodev_request_id", None)
    if isinstance(existing, str) and existing:
        return existing
    value = request.headers.get("x-request-id") or uuid.uuid4().hex
    request.state.aodev_request_id = value
    return value


class _AgentPatchValidationError(Exception):
    """Raised inside the store's patch transaction for an invalid merge patch.

    The store rolls the transaction back and propagates the error, so a failed
    validation leaves the saved agent unchanged.
    """

    def __init__(self, field: str, detail: str) -> None:
        self.field = field
        self.detail = detail
        super().__init__(detail)


def _report_request_error(
    request: Request,
    *,
    component: str,
    operation: str,
    error: BaseException | None = None,
    kind: str | None = None,
    status: int | None = None,
    diagnostic: Any = None,
    backend_id: str | None = None,
    session_id: str | None = None,
    turn_id: str | None = None,
) -> None:
    """Account for one request failure and mark the request as reported."""

    request.state.aodev_error_reported = True
    report_server_error(
        component,
        operation,
        error=error,
        kind=kind,
        status=status,
        diagnostic=diagnostic,
        backend_id=backend_id,
        request_id=_request_id(request),
        session_id=session_id,
        turn_id=turn_id,
    )


def _request_operation(request: Request) -> str:
    route = request.scope.get("route")
    name = getattr(route, "name", None)
    if isinstance(name, str) and name:
        return name
    return f"{request.method} {request.url.path}"


def _problem_response(
    request: Request,
    *,
    typ: str,
    title: str,
    status: int,
    code: str,
    detail: str | None = None,
    headers: Mapping[str, str] | None = None,
    errors: list[str] | None = None,
    active_turn_id: str | None = None,
    blocking_session_ids: tuple[str, ...] = (),
    blockers: tuple[dict[str, str], ...] = (),
    cycle: tuple[dict[str, str], ...] = (),
    archive_candidates: list[dict[str, Any]] | None = None,
    section_candidates: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    if status >= 500 and not getattr(request.state, "aodev_error_reported", False):
        _report_request_error(
            request,
            component="http",
            operation=_request_operation(request),
            kind=f"http_{status}",
            status=status,
            diagnostic=f"code={code}",
        )
    body = problem_dto(
        typ=typ,
        title=title,
        status=status,
        code=code,
        detail=detail,
        instance=str(request.url.path),
        active_turn_id=active_turn_id,
        blocking_session_ids=blocking_session_ids,
        blockers=blockers,
        cycle=cycle,
        archive_candidates=archive_candidates,
        section_candidates=section_candidates,
    )
    if errors is not None:
        body.errors = errors
    response_headers = {
        "x-request-id": _request_id(request),
        "content-type": "application/problem+json",
    }
    if headers:
        response_headers.update(headers)
    dump_kwargs: dict[str, Any] = {"mode": "json", "exclude_none": True}
    if errors is None:
        dump_kwargs["exclude"] = {"errors"}
    return JSONResponse(
        body.model_dump(**dump_kwargs),
        status_code=status,
        headers=response_headers,
    )


def _managed_config_problem(
    request: Request,
    status: int,
    code: str,
    title: str,
    *,
    detail: str | None = None,
    errors: list[str] | None = None,
) -> JSONResponse:
    problem_type = code.replace("_", "-")
    return _problem_response(
        request,
        typ=f"https://aodev.dev/problems/{problem_type}",
        title=title,
        status=status,
        code=code,
        detail=detail,
        errors=errors,
    )


def _json_response(
    request: Request,
    body: Any,
    status: int = 200,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    response_headers = {"x-request-id": _request_id(request)}
    if headers:
        response_headers.update(headers)
    return JSONResponse(body, status_code=status, headers=response_headers)


def _turn_response(request: Request, turn: Turn) -> JSONResponse:
    dto = turn_to_dto(turn)
    return _json_response(
        request, dto.model_dump(mode="json", exclude={"source"} if dto.source is None else None)
    )


def _sse_frame(event_type: str, event_id: int | str, data: Any) -> str:
    if hasattr(data, "model_dump"):
        approval_request = (
            data.approval_request if isinstance(data, event_models.TurnEvent) else None
        )
        data = data.model_dump(mode="json", exclude_none=True)
        if approval_request is not None and approval_request.preview is not None:
            data["approval_request"]["preview"] = approval_request.preview.model_dump(mode="json")
    payload = (
        data
        if isinstance(data, str)
        else json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    )
    return f"event: {event_type}\nid: {event_id}\ndata: {payload}\n\n"


def _heartbeat_frame() -> str:
    return ": heartbeat\n\n"


def _sse_headers(request: Request) -> dict[str, str]:
    return {
        "cache-control": "no-store",
        "x-accel-buffering": "no",
        "x-request-id": _request_id(request),
    }


def _is_public_path(method: str, path: str) -> bool:
    if method == "GET" and re.fullmatch(
        r"/v1/mcp-integrations/[A-Za-z0-9_-]{1,128}/authorization/callback", path
    ):
        return True
    if path in {"/v1/info", "/v1/backends"}:
        return method == "GET"
    match = re.fullmatch(r"/v1/backends/[^/]+(?:/(check))?", path)
    if match is None:
        return False
    return (method == "GET" and match.group(1) is None) or (
        method == "POST" and match.group(1) == "check"
    )


def _viewer_author() -> Author:
    """Resolve the identity of the viewer behind the current request.

    This one resolution backs both ``getMe`` and ``createTurn``, so the viewer
    and the user message it submits always report the same identity, whether or
    not authentication is enabled. The id is independent of token material, so
    rotating a credential never changes who a request is seen as.
    """

    return local_human_author()


async def _can_access_session(actor: Author, session: Session | BoardSessionState) -> bool:
    """The local viewer owns all sessions on this server."""
    return True


def _web_file(web_dir: str | None, path: str) -> Path | None:
    if not web_dir or path == "/v1" or path.startswith("/v1/"):
        return None
    try:
        root = Path(web_dir).resolve()
        candidate = (root / (path.lstrip("/") or "index.html")).resolve()
        return candidate if candidate.is_relative_to(root) and candidate.is_file() else None
    except (OSError, RuntimeError):
        return None


def _valid_loopback_host(value: str, allowed_hosts: tuple[str, ...]) -> bool:
    """Validate a Host value without trusting forwarded headers."""
    import ipaddress

    host = value.strip().lower()
    if host.startswith("["):
        end = host.find("]")
        if end < 0:
            return False
        suffix = host[end + 1 :]
        if suffix and (not suffix.startswith(":") or not suffix[1:].isdigit()):
            return False
        host = host[1:end]
    elif host.count(":") == 1:
        host, port = host.rsplit(":", 1)
        if not port.isdigit():
            return False
    if host in {"localhost", "localhost.localdomain"}:
        return True
    try:
        if ipaddress.ip_address(host).is_loopback:
            return True
    except ValueError:
        pass
    return host in {item.lower() for item in allowed_hosts}


def _prefers_html(accept: str) -> bool:
    qualities = {}
    for item in accept.split(","):
        parts = [part.strip() for part in item.split(";")]
        quality = 1.0
        for parameter in parts[1:]:
            if parameter.startswith("q="):
                try:
                    quality = float(parameter[2:])
                except ValueError:
                    quality = 0.0
        if 0 <= quality <= 1:
            qualities[parts[0].lower()] = quality
    wildcard = qualities.get("*/*", 0)
    application = qualities.get("application/*", wildcard)
    html = qualities.get("text/html", qualities.get("text/*", wildcard))
    other = max(
        qualities.get("application/json", application),
        qualities.get("application/problem+json", application),
    )
    return html > 0 and html > other


class _ServerErrorReportingMiddleware:
    """Report an unhandled request failure once before Starlette renders 500."""

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request = Request(scope, receive)
        try:
            with server_error_context(request_id=_request_id(request)):
                await self._app(scope, receive, send)
        except Exception as exc:
            _report_request_error(
                request,
                component="http",
                operation=_request_operation(request),
                error=exc,
                status=500,
            )
            raise


class _AuthMiddleware:
    """Bearer authentication for non-public paths when a token is configured."""

    def __init__(self, app, settings: ServerSettings, routes: list[Route]) -> None:
        self._app = app
        self._settings = settings
        self._routes = routes

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and _is_loopback(self._settings.host):
            request = Request(scope, receive)
            hosts = request.headers.getlist("host")
            if len(hosts) != 1 or not _valid_loopback_host(hosts[0], self._settings.allowed_hosts):
                await _problem_response(
                    request,
                    typ="https://aodev.dev/problems/invalid-host",
                    title="Invalid Host",
                    status=400,
                    code="invalid_host",
                )(scope, receive, send)
                return
        if scope["type"] == "http":
            request = Request(scope, receive)
            if (
                request.method == "OPTIONS"
                and self._settings.cors_origins
                and "origin" in request.headers
                and "access-control-request-method" in request.headers
            ):
                await self._app(scope, receive, send)
                return
            routes = [
                route
                for route in self._routes
                if route.path != "/{path:path}"
                or _web_file(self._settings.web_dir, scope["path"]) is not None
            ]
            matches = [route.matches(scope)[0] for route in routes]
            if Match.FULL not in matches:
                request = Request(scope, receive)
                status = 405 if Match.PARTIAL in matches else 404
                code = "method_not_allowed" if status == 405 else "not_found"
                allowed = sorted(
                    {
                        method
                        for route, match in zip(routes, matches, strict=True)
                        if match == Match.PARTIAL
                        for method in (route.methods or set())
                    }
                )
                headers = {"Vary": "Accept"}
                if allowed:
                    headers["Allow"] = ", ".join(allowed)
                if _prefers_html(request.headers.get("accept", "")):
                    message = "Method not allowed" if status == 405 else "Page not found"
                    link = (
                        '<a href="/">Return to the application</a>'
                        if self._settings.web_dir
                        else "This is an API server."
                    )
                    response = HTMLResponse(
                        f"<!doctype html><title>{message}</title><h1>{message}</h1><p>{link}</p>",
                        status_code=status,
                        headers={
                            **headers,
                            "Content-Security-Policy": (
                                "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"
                            ),
                        },
                    )
                else:
                    response = _problem_response(
                        request,
                        typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
                        title="Method not allowed" if status == 405 else "Not found",
                        status=status,
                        code=code,
                        headers=headers,
                    )
                await response(scope, receive, send)
                return
        if (
            scope["type"] != "http"
            or _is_public_path(scope["method"], scope["path"])
            or (
                scope["method"] in {"GET", "HEAD"}
                and (
                    _web_file(self._settings.web_dir, scope["path"]) is not None
                    or (self._settings.web_dir is not None and scope["path"] == "/web-config.js")
                )
            )
        ):
            await self._app(scope, receive, send)
            return
        request = Request(scope, receive)
        if not self._settings.auth_enabled:
            await self._app(scope, receive, send)
            return
        try:
            expected = (
                read_token(self._settings.token_file)
                if self._settings.token_file is not None
                else self._settings.token
            )
        except TokenError:
            expected = None
        provided = request.headers.get("authorization", "")
        if not provided.startswith("Bearer "):
            await _problem_response(
                request,
                typ="https://aodev.dev/problems/unauthorized",
                title="Unauthorized",
                status=401,
                code="unauthorized",
                detail="missing bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
            return
        token = provided[len("Bearer ") :]
        if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
            await _problem_response(
                request,
                typ="https://aodev.dev/problems/unauthorized",
                title="Unauthorized",
                status=401,
                code="unauthorized",
                detail="invalid bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )(scope, receive, send)
            return
        await self._app(scope, receive, send)


class _RequestSizeMiddleware:
    """Refuse bodies larger than ``max_request_bytes``."""

    def __init__(self, app, max_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request = Request(scope, receive)
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                length = int(content_length)
            except ValueError:
                length = 0
            if length > self._max_bytes:
                await _problem_response(
                    request,
                    typ="https://aodev.dev/problems/payload-too-large",
                    title="Payload Too Large",
                    status=413,
                    code="payload_too_large",
                    detail="request body exceeds the configured maximum",
                )(scope, receive, send)
                return
        await self._app(scope, receive, send)


class _RequestLoggingMiddleware:
    """One INFO line per request: method, route template, status, duration, request id."""

    def __init__(self, app) -> None:
        self._app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request = Request(scope, receive)
        start = time.monotonic()
        request_id = _request_id(request)
        status_holder = {"value": 0}

        async def _send(message):
            if message["type"] == "http.response.start":
                status_holder["value"] = message["status"]
                headers = list(message.get("headers", []))
                headers.append((b"x-request-id", request_id.encode()))
                message["headers"] = headers
            await send(message)

        try:
            await self._app(scope, receive, _send)
        finally:
            duration_ms = int((time.monotonic() - start) * 1000)
            route = scope.get("route")
            route_template = getattr(route, "path", scope["path"]) if route else scope["path"]
            logger.info(
                "method={} route={} status={} duration_ms={} request_id={}",
                request.method,
                route_template,
                status_holder["value"],
                duration_ms,
                request_id,
            )


def _storage_inventory(store: SessionStore) -> dict[str, Any]:
    """Report the running storage implementation and details from the store."""

    if isinstance(store, SqliteSessionStore):
        return {"type": "sqlite", "path": str(store.db_path), "details": {}}
    if isinstance(store, InMemorySessionStore):
        return {"type": "in-memory", "path": None, "details": {}}
    return {"type": "unknown", "path": None, "details": {}}


def _memory_inventory(memory: Any) -> dict[str, Any]:
    """Report the running memory implementation from the composed memory object."""

    if isinstance(memory, SqliteMemoryStore):
        return {"implementation": "sqlite", "details": {}}
    if isinstance(memory, StubMemory):
        return {"implementation": "in-memory", "details": {}}
    return {"implementation": "unknown", "details": {}}


def _backends_inventory(
    backends: Mapping[str, Any],
    backend_configs: Mapping[str, BackendConfig] | None,
) -> list[dict[str, Any]]:
    """Report configured backend identity and model from backend configuration."""

    configs = (
        backend_configs
        if backend_configs is not None
        else {
            backend_id: BackendConfig(id=backend_id, kind="", params={}) for backend_id in backends
        }
    )
    return [
        {"id": config.id, "kind": config.kind, "model": config.params.get("model")}
        for config in configs.values()
    ]


def _tools_inventory(tools: ToolRegistry | None) -> list[dict[str, Any]]:
    """Report registered tools with their availability."""

    if tools is None:
        return []
    return [{"name": spec.name, "availability": "available"} for spec in tools.specs()]


def _config_inventory(config_snapshot: ConfigSnapshot | None) -> dict[str, Any]:
    """Report the sanitized startup configuration snapshot."""

    if config_snapshot is None:
        return {"source": "unavailable", "file": None, "contents": None}
    return {
        "source": config_snapshot.source,
        "file": config_snapshot.file,
        "contents": config_snapshot.contents,
    }


def create_app(
    *,
    settings: ServerSettings,
    backends: Mapping[str, Any],
    backend_configs: Mapping[str, BackendConfig] | None = None,
    store: SessionStore,
    turn_store: TurnStore,
    tools: ToolRegistry | None = None,
    inventory_tools: ToolRegistry | None = None,
    integrations: IntegrationService | None = None,
    mcp_enabled: bool = True,
    workspace_root: Path | None = None,
    data_dir: Path | None = None,
    disk_skills_snapshot: tuple[DiskSkillMetadata, ...] | None = None,
    skill_install_source: GitHubSkillSource | None = None,
    skill_install_enabled: bool = True,
    skill_context: SkillContext | None = None,
    skill_workspace_roots: tuple[Path, ...] = (),
    change_plan_settings: ChangePlanSettings | None = None,
    change_plans_enabled: bool = True,
    configuration_review_enabled: bool = False,
    subagent_delegation_enabled: bool = True,
    built_in_skill_roots: tuple[Path, ...] = (),
    user_input_guide_enabled: bool = True,
    exec_enabled: bool = False,
    edit_enabled: bool = False,
    write_enabled: bool = False,
    memory_obj: Memory | None = None,
    documentation_obj: DocumentationSource | None = None,
    memory_tools_enabled: bool = True,
    memory_digest_budget_bytes: int = DEFAULT_MEMORY_DIGEST_BUDGET_BYTES,
    memory_save_on_events: bool = True,
    repetition_min_fragment_length: int = DEFAULT_MIN_FRAGMENT_LENGTH,
    repetition_repeat_count: int = DEFAULT_REPEAT_COUNT,
    system_information_enabled: bool = True,
    config_snapshot: ConfigSnapshot | None = None,
    system_config: SystemConfig | None = None,
    system_config_sources: SystemConfigSources | None = None,
    managed_config_store: ManagedConfigurationStore | None = None,
    openrouter_supported: bool = False,
    opencode_supported: bool = False,
    openspec_probe: OpenSpecProbe | None = None,
    clock,
    ids,
) -> Starlette:
    """Build the Starlette application and the detached turn runner.

    When ``tools`` is given (conformance/tests) it is used as-is. Otherwise the
    runner builds a fresh registry per turn from ``build_tools`` keyed by the
    backend's declared tool mode and the configured workspace root. ``inventory_tools``,
    when given, is used for the protected inventory endpoint; otherwise the
    default backend's registry is used.
    When ``system_config`` is supplied (a sanitized ``SystemConfig`` snapshot
    captured at startup), the protected ``getSystemConfig`` and
    ``getSystemConfigSources`` routes are registered and the
    ``system-configuration`` capability is advertised.
    ``configuration_review_enabled`` wires the staged submission and review workflow
    for integration testing. Production capability advertisement requires approval
    support as well.
    """

    enable_server_error_reporting()
    resolved_skill_context = resolve_skill_context(workspace_root, skill_context)
    active_workspace_id = resolved_skill_context.workspace_id
    project_workspace_root = (
        project_workspace_roots(resolved_skill_context).get(active_workspace_id)
        if active_workspace_id is not None
        else None
    )
    projects_supported = project_workspace_root is not None and isinstance(
        store, ProjectManagementStore
    )
    session_project_move_supported = projects_supported and callable(
        getattr(store, "update_session", None)
    )
    board_store = store if projects_supported and isinstance(store, ProjectBoardStore) else None
    openspec_store = (
        store
        if projects_supported
        and isinstance(store, ProjectManagementStore)
        and openspec_probe is not None
        else None
    )
    panel_store = (
        store
        if isinstance(store, SessionPanelStore)
        and (board_store is not None or isinstance(store, ProjectBoardRunStore))
        else None
    )
    session_panel_supported = panel_store is not None
    agents_supported = isinstance(store, AgentStore)
    board_runs_supported = (
        isinstance(board_store, ProjectBoardRunStore)
        and agents_supported
        and isinstance(store, TurnAdmissionStore)
    )
    board_state_store = (
        store if store is turn_store and isinstance(store, BoardSessionStateStore) else None
    )
    board_launch_store = (
        board_store
        if board_runs_supported
        and board_state_store is not None
        and isinstance(board_store, BoardSessionLaunchStore)
        else None
    )
    task_link_store = (
        store
        if settings.auth_enabled
        and projects_supported
        and board_store is store
        and board_state_store is not None
        and isinstance(store, TaskSessionLinkStore)
        else None
    )
    board_work_store = (
        store
        if settings.auth_enabled
        and board_store is store
        and board_state_store is not None
        and isinstance(store, BoardWorkStore)
        and task_link_store is store
        else None
    )
    board_result_cursor = ScopedPageCursor()
    scenario_runs_supported = (
        board_runs_supported and isinstance(store, SqliteSessionStore) and store is turn_store
    )
    available_board_types = board_task_types(
        runs=board_runs_supported, scenarios=scenario_runs_supported
    )
    skills_supported = agents_supported and isinstance(store, ManagedSkillStore)
    board_run_skill_store = (
        board_work_store
        if board_runs_supported
        and skills_supported
        and isinstance(board_work_store, SqliteSessionStore)
        else None
    )
    user_input_supported = isinstance(store, UserInputStore)
    tool_approval_supported = isinstance(store, ToolApprovalStore)
    board_edits_supported = (
        settings.auth_enabled
        and board_store is not None
        and tool_approval_supported
        and isinstance(store, BoardEditStore)
        and store is turn_store
    )
    board_artifact_reader = (
        BoardArtifactReader(store, openspec_probe)
        if openspec_store is not None
        and openspec_probe is not None
        and board_work_store is not None
        and board_edits_supported
        and isinstance(store, BoardArtifactStore)
        and isinstance(store, ArtifactApprovalStore)
        else None
    )
    openspec_observer = (
        OpenSpecChangeObserver(
            store, board_artifact_reader.observe if board_artifact_reader else None
        )
        if openspec_store is not None
        else None
    )
    branch_store = store if isinstance(store, SqliteSessionStore) and store is turn_store else None
    delegation_supported = subagent_delegation_enabled and branch_store is not None
    integrations = integrations if skills_supported and integrations and integrations.ids else None
    mcp_service = (
        McpIntegrationService(
            store,
            IntegrationCredentials(store.db_path.with_name(store.db_path.name + ".mcp-key")),
            ids,
            clock=clock,
        )
        if mcp_enabled
        and settings.auth_enabled
        and integrations is not None
        and isinstance(store, SqliteSessionStore)
        else None
    )
    turn_integrations = (
        CombinedIntegrationProvider(integrations, mcp_service)
        if integrations is not None and mcp_service is not None
        else integrations
    )
    memory_service = MemoryService(
        memory_obj if memory_obj is not None else StubMemory(),
        clock=clock,
        documentation=documentation_obj,
    )
    memory_save_supported = (
        agents_supported
        and memory_tools_enabled
        and memory_service.supports_agent_tools
        and isinstance(store, MemorySaveStore)
    )
    system_information_supported = agents_supported and system_information_enabled
    # The shared store doubles as the agent store when it implements the agent
    # operations; both the in-memory and SQLite stores do. Agent routes and the
    # ``agents`` capability are only wired when the feature is present.
    skill_catalog_supported = projects_supported and skills_supported
    skill_install_supported = skills_supported and skill_install_enabled
    memory_supported = isinstance(memory_obj, Memory) and callable(
        getattr(memory_obj, "statistics", None)
    )
    memory_scope_filter_supported = (
        memory_supported and getattr(memory_obj, "supports_exact_scope_filter", False) is True
    )
    workspace_install_supported = skill_install_supported and workspace_install_eligible(
        workspace_root, active_workspace_id
    )
    disk_skills_supported = skills_supported and (
        disk_skills_snapshot is not None or workspace_install_supported
    )
    disk_skills_catalog = list(disk_skills_snapshot or ())
    disk_skill_paths = {
        item.skill_ref for item in disk_skills_catalog if item.skill_ref is not None
    }
    install_source = skill_install_source or GitHubSkillSource()
    effective_backend_configs: Mapping[str, BackendConfig] = (
        backend_configs
        if backend_configs is not None
        else {
            backend_id: BackendConfig(id=backend_id, kind="", params={}) for backend_id in backends
        }
    )
    backend_bindings = backend_model_bindings(effective_backend_configs)
    plan_service = ChangePlanService.for_store(
        store,
        enabled=change_plans_enabled,
        settings=change_plan_settings or ChangePlanSettings(),
        backends={
            key: backend
            for key, backend in backends.items()
            if key not in effective_backend_configs or effective_backend_configs[key].enabled
        },
        backend_models=backend_bindings,
        clock=clock,
        ids=ids,
    )
    plan_store = store if plan_service is not None and isinstance(store, ChangePlanStore) else None
    session_commands_supported = isinstance(store, CommandHistoryStore)
    backend_error_history_supported = isinstance(store, BackendErrorHistoryStore)
    plan_cursor = ScopedPageCursor()
    catalog_backend_ids = {
        backend_id
        for backend_id, config in effective_backend_configs.items()
        if isinstance(backends.get(backend_id), BackendModelCatalog)
        or (
            config.kind in {"ollama", "reflection", "openrouter", "opencode"} and not config.enabled
        )
    }

    role_api = None
    if skills_supported and isinstance(store, AgentRoleStore):
        role_catalog = AgentDefaultsCatalog(
            skills=store,
            workspace_roots=project_workspace_roots(resolved_skill_context, skill_workspace_roots),
            built_in_roots=built_in_skill_roots,
            integration_ids=integrations.ids if integrations is not None else (),
            mcp_service=mcp_service,
            tool_names=tuple(spec.name for spec in (inventory_tools or tools).specs())
            if inventory_tools is not None or tools is not None
            else (),
            system_information=system_information_supported,
            memory_save_on_events=memory_save_on_events,
        )
        role_api = RoleRoutes(
            store,
            role_catalog,
            ids,
            active_workspace_id,
            _json_response,
            _problem_response,
            lambda request, detail, errors: _agent_validation_problem(request, detail, errors),
        )

    def advertised_capabilities() -> list[str]:
        capabilities = [
            "sessions",
            "turns",
            "turn-events-resume",
            "backends",
            "system-inventory",
            "tool-call-labels",
            "catalog-name-sort",
        ]
        if agents_supported:
            capabilities.extend(("agents", "agent-scope", "memory-permissions-v2"))
            capabilities.append("agent-memory-tools")
            capabilities.append("multi-agent-chats")
            capabilities.append("group-chat-mentions")
        if role_api is not None and role_api.ready:
            capabilities.append("agent-roles")
            capabilities.append("session-roles")
        if system_information_supported:
            capabilities.append("agent-system-information")
        if memory_save_supported:
            capabilities.append("agent-memory-save-events")
        if integrations is not None:
            capabilities.append("integrations")
        if mcp_service is not None:
            capabilities.append("mcp-integrations")
        if projects_supported:
            capabilities.append("projects")
        if session_project_move_supported:
            capabilities.append("session-project-move")
        if board_store is not None:
            capabilities.append("project-kanban-board")
        if board_work_store is not None:
            capabilities.append("task-result-history")
        if board_run_skill_store is not None:
            capabilities.append("task-run-skill")
        if task_link_store is not None:
            capabilities.append("task-session-links")
        if board_runs_supported:
            capabilities.append("project-board-runs")
        if board_launch_store is not None:
            capabilities.append("project-board-session-summaries")
        if scenario_runs_supported:
            capabilities.extend(
                ("scenario-runs-ideas", "scenario-runs-review", "scenario-runs-debate")
            )
        if openspec_store is not None:
            capabilities.extend(("openspec", "openspec-artifact-references"))
        if session_panel_supported:
            capabilities.append("session-panel")
        if skills_supported:
            capabilities.extend(("skills", "skill-references"))
        if skill_catalog_supported:
            capabilities.append("project-skill-catalog")
        if disk_skills_supported:
            capabilities.append("disk-skills")
        if disk_skills_snapshot is not None or built_in_skill_roots:
            capabilities.append("built-in-skills")
        if skill_install_supported:
            capabilities.append("skill-installation")
        if catalog_backend_ids:
            capabilities.append("backend-model-catalog")
        if openrouter_supported:
            capabilities.append("openrouter-backend")
        if opencode_supported:
            capabilities.append("opencode-backend")
        if system_config is not None:
            capabilities.append("system-configuration")
            if managed_config_store is not None:
                capabilities.append("system-configuration-write")
        if memory_supported:
            capabilities.append("memory")
            capabilities.append("memory-write-v2")
        if memory_supported and memory_service.supports_documentation:
            capabilities.append("built-in-documentation")
        if memory_scope_filter_supported:
            capabilities.append("memory-scope-filter")
        if user_input_supported:
            capabilities.append("user-input")
        if tool_approval_supported:
            capabilities.append("tool-approvals")
        if board_edits_supported:
            capabilities.append("project-board-edit-approval")
        if (
            board_edits_supported
            and board_work_store is not None
            and isinstance(board_store, BoardRelationStore)
        ):
            capabilities.append("task-relations")
        if board_artifact_reader is not None:
            capabilities.append("task-artifact-references")
        if branch_store is not None:
            capabilities.append("session-branching")
        if delegation_supported:
            capabilities.append("subagent-delegation")
        if isinstance(store, InterruptionStore):
            capabilities.append("stream-repetition-detection")
        if plan_store is not None:
            capabilities.extend(("change-plans", "change-plan-review"))
            if configuration_review_enabled and role_api is not None:
                capabilities.append("change-plan-edits")
        if session_commands_supported:
            capabilities.append("session-commands")
        if backend_error_history_supported:
            capabilities.append("session-backend-errors")
        return capabilities

    system_information_factory = None
    if system_information_supported:
        system_information_factory = SystemInformationFactory(
            store=store,
            backends=backends,
            configs=effective_backend_configs,
            catalog_backend_ids=catalog_backend_ids,
            capabilities=tuple(advertised_capabilities()),
            workspace_roots=project_workspace_roots(resolved_skill_context, skill_workspace_roots),
            built_in_roots=built_in_skill_roots,
            memory=memory_service,
            config=system_config,
            managed_config=managed_config_store,
            defaults=role_api.catalog if role_api is not None else None,
            integrations=integrations,
            config_editable=(
                managed_config_store is not None and not managed_config_store.read_only
            ),
        )

    runner = TurnRunner(
        store=store,
        board_types=available_board_types,
        board_edits_enabled=board_edits_supported,
        board_history_enabled=board_work_store is not None,
        board_artifact_reader=board_artifact_reader,
        turn_store=turn_store,
        backends=backends,
        memory=memory_service,
        memory_tools_enabled=memory_tools_enabled,
        memory_digest_budget_bytes=memory_digest_budget_bytes,
        memory_save_on_events=memory_save_on_events,
        role_catalog=role_api.catalog if role_api is not None else None,
        repetition_min_fragment_length=repetition_min_fragment_length,
        repetition_repeat_count=repetition_repeat_count,
        tools=tools,
        integrations=turn_integrations,
        workspace_root=workspace_root,
        skill_context=resolved_skill_context,
        skill_workspace_roots=skill_workspace_roots,
        change_plan_settings=change_plan_settings,
        change_plans_enabled=False,
        delegation_launch_enabled=delegation_supported,
        change_plan_service=plan_service,
        configuration_review_enabled=configuration_review_enabled,
        managed_config=managed_config_store,
        backend_models=backend_bindings,
        built_in_skill_roots=built_in_skill_roots,
        user_input_guide_enabled=user_input_guide_enabled,
        exec_enabled=exec_enabled,
        edit_enabled=edit_enabled,
        write_enabled=write_enabled,
        system_information_factory=system_information_factory,
        openspec_observer=openspec_observer,
        clock=clock,
        ids=ids,
        settings=settings,
    )

    # -- session commands -------------------------------------------------

    async def _can_read_resource(actor: Author, session: Session, resource: str) -> bool:
        return True

    commands: SessionCommands | None = None
    if session_commands_supported:
        commands = runner.session_commands(
            data_dir if data_dir is not None else Path.cwd(),
            _can_access_session,
            can_read_resource=_can_read_resource,
        )

    @asynccontextmanager
    async def _lifespan(app: Starlette) -> AsyncIterator[None]:
        """Reconcile orphaned turns on startup and shut down gracefully."""
        try:
            if workspace_root is not None:
                await run_in_threadpool(recover_workspace_publications, workspace_root)
            if role_api is not None:
                roots = await resolve_project_workspace_roots(
                    store,
                    role_api.catalog.workspace_roots,
                    change_plan_settings.workspace_parent if change_plan_settings else None,
                )
                role_api.catalog = replace(role_api.catalog, workspace_roots=roots)
                try:
                    await migrate_role_settings(store, role_api.catalog)
                except (AgentDefaultsUnavailable, OSError, ValueError) as exc:
                    role_api.ready = False
                    report_server_error("startup", "agent_role_migration", error=exc)
            await runner.start()
        except Exception as exc:
            report_server_error("startup", "lifespan", error=exc)
            raise
        try:
            yield
        finally:
            try:
                try:
                    await runner.shutdown(settings.shutdown_grace_seconds)
                finally:
                    if mcp_service is not None:
                        await mcp_service.close()
            except Exception as exc:
                report_server_error("shutdown", "lifespan", error=exc)
                raise

    # ------------------------------------------------------------------ routes

    async def get_info(request: Request) -> Response:
        capabilities = advertised_capabilities()
        try:
            server_version = package_version("aodev-server")
        except PackageNotFoundError:
            server_version = None
        excluded_fields = set()
        if server_version is None:
            excluded_fields.add("server_version")
        if not agents_supported and not projects_supported:
            excluded_fields.add("active_workspace_id")
        return _json_response(
            request,
            info_dto(
                version="1.0.0",
                server_version=server_version,
                implementation="python-mvp",
                capabilities=capabilities,
                active_workspace_id=active_workspace_id,
            ).model_dump(
                mode="json",
                exclude=excluded_fields or None,
            ),
        )

    async def get_me(request: Request) -> Response:
        """The current viewer, resolved after bearer validation or auth-disabled."""

        viewer = _viewer_author()
        participant = session_models.Participant(kind=viewer.kind, id=viewer.id)
        return _json_response(request, participant.model_dump(mode="json", exclude_none=True))

    async def get_inventory(request: Request) -> Response:
        """Protected runtime component inventory and sanitized startup configuration."""

        storage = _storage_inventory(store)
        memory_info = _memory_inventory(memory_obj)
        backends_list = _backends_inventory(backends, backend_configs)
        resolved_tools = inventory_tools if inventory_tools is not None else tools
        tools_list = _tools_inventory(resolved_tools)
        config = _config_inventory(config_snapshot)

        payload = {
            "storage": storage,
            "memory": memory_info,
            "backends": backends_list,
            "tools": tools_list,
            "config": config,
        }
        dto = inventory_models.Inventory.model_validate(payload)
        return _json_response(request, dto.model_dump(mode="json"))

    def _memory_problem(
        request: Request,
        status: int,
        code: str,
        title: str,
        *,
        error: BaseException | None = None,
        operation: str = "memory",
    ) -> JSONResponse:
        if status >= 500:
            _report_request_error(
                request,
                component="memory",
                operation=operation,
                error=error,
                kind=code,
                status=status,
            )
        return _problem_response(
            request,
            typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
            title=title,
            status=status,
            code=code,
            errors=["request"] if status == 400 else None,
        )

    def _memory_scope(value: Any) -> CoreMemoryScope:
        data = value.model_dump(mode="json", exclude_none=True)
        return CoreMemoryScope(MemoryScopeKind(data["kind"]), data.get("binding_id"))

    def _memory_entry(record: MemoryRecord) -> dict[str, Any]:
        return {
            "id": record.id,
            "text": record.text,
            "scope": {"kind": record.scope.kind.value, "binding_id": record.scope.binding_id},
            "source": asdict(record.source),
            "metadata": dict(record.metadata),
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "deleted_at": record.deleted_at,
            "origin": record.origin.value,
            "audiences": [audience.value for audience in record.audiences],
            "document": record.document,
            "heading": record.heading,
        }

    def _memory_query(
        request: Request, *, allow_exact_scope: bool = False
    ) -> tuple[MemoryQuery, int]:
        params = request.query_params
        mode = MemoryMode(params.get("mode", "relevant"))
        include_deleted = params.get("include_deleted", "false")
        if include_deleted not in {"true", "false"}:
            raise ValueError("include_deleted must be a boolean")
        limit_text = params.get("limit", "50")
        limit = int(limit_text)
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200")
        context = MemoryContext(
            workspace_id=params.get("workspace_id"),
            project_id=params.get("project_id"),
            agent_id=params.get("agent_id"),
            user_id=params.get("user_id"),
        )
        if any(
            value is not None and _OPAQUE_ID.fullmatch(value) is None
            for value in (
                context.workspace_id,
                context.project_id,
                context.agent_id,
                context.user_id,
            )
        ):
            raise ValueError("context selectors must be opaque IDs")
        exact_scope = None
        if allow_exact_scope and ("scope_kind" in params or "scope_id" in params):
            kind, binding = params.get("scope_kind"), params.get("scope_id")
            if (
                not memory_scope_filter_supported
                or kind is None
                or binding is None
                or _OPAQUE_ID.fullmatch(binding) is None
            ):
                raise ValueError("invalid exact scope filter")
            exact_scope = CoreMemoryScope(MemoryScopeKind(kind), binding)
        origin_text = params.get("origin")
        audience_text = params.get("audience")
        origin = MemoryOrigin(origin_text) if origin_text is not None else None
        audience = None
        if audience_text is not None:
            if audience_text not in {"user", "developer", "all"}:
                raise ValueError("audience must be user, developer or all")
            if origin is MemoryOrigin.stored:
                raise ValueError("origin=stored cannot be combined with an audience")
            origin = MemoryOrigin.built_in
            if audience_text != "all":
                audience = MemoryAudience(audience_text)
        return (
            MemoryQuery(
                context,
                mode,
                include_deleted == "true",
                exact_scope,
                origin or MemoryOrigin.stored,
                audience,
            ),
            limit,
        )

    async def _memory_body(request: Request, model: Any) -> Any:
        content_type = request.headers.get("content-type", "").split(";", 1)[0]
        if content_type.strip().lower() != "application/json":
            raise ValueError("Expected application/json")
        try:
            data = await request.json()
            return model.model_validate(data)
        except (ValueError, ValidationError, RecursionError) as error:
            raise ValueError("Invalid memory request") from error

    async def create_memory_entry_v2(request: Request) -> Response:
        try:
            body = await _memory_body(request, MemoryEntryCreateV2)
            result = await memory_service.add(
                body.text,
                context=MemoryWriteContext(
                    workspace_id=active_workspace_id,
                    user_id=_viewer_author().id,
                    method=MemoryWriteMethod.api,
                ),
                metadata=body.metadata if body.metadata is not None else {},
            )
            dto = MemoryEntry.model_validate(_memory_entry(result.record))
            headers = (
                {"Memory-Redacted-Kinds": ", ".join(result.redacted_kinds)}
                if result.redacted_kinds
                else None
            )
            return _json_response(
                request,
                dto.model_dump(mode="json"),
                201 if result.created else 200,
                headers=headers,
            )
        except ValueError:
            return _memory_problem(request, 400, "validation_error", "Validation error")
        except (StorageError, OSError) as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def create_session_memory_entry_v2(request: Request) -> Response:
        try:
            body = await _memory_body(request, MemoryEntryCreateV2)
            session = await store.get(request.path_params["session_id"])
            workspace_id = active_workspace_id
            if session.project_id is not None and isinstance(store, ProjectManagementStore):
                project = await store.get_project(
                    session.project_id, workspace_id=active_workspace_id
                )
                workspace_id = project.workspace_id
            result = await memory_service.add(
                body.text,
                context=MemoryWriteContext(
                    session=session,
                    workspace_id=workspace_id,
                    user_id=_viewer_author().id,
                    method=MemoryWriteMethod.api,
                ),
                metadata=body.metadata if body.metadata is not None else {},
            )
            dto = MemoryEntry.model_validate(_memory_entry(result.record))
            headers = (
                {"Memory-Redacted-Kinds": ", ".join(result.redacted_kinds)}
                if result.redacted_kinds
                else None
            )
            return _json_response(
                request,
                dto.model_dump(mode="json"),
                201 if result.created else 200,
                headers=headers,
            )
        except (SessionNotFound, ProjectNotFound):
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-not-found",
                title="Session not found",
                status=404,
                code="session_not_found",
            )
        except ValueError:
            return _memory_problem(request, 400, "validation_error", "Validation error")
        except (StorageError, OSError) as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def retire_memory_write(request: Request) -> Response:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/memory-write-version-retired",
            title="Memory write version retired",
            status=410,
            code="memory_write_version_retired",
            detail="Use the corresponding v2 Memory write operation.",
        )

    async def list_memory_entries(request: Request) -> Response:
        try:
            query, limit = _memory_query(request, allow_exact_scope=True)
            page = await memory_service.list(limit, request.query_params.get("cursor"), query=query)
            dto = MemoryEntryPage(
                items=[_memory_entry(item) for item in page.items], cursor=page.cursor
            )
            payload = dto.model_dump(mode="json")
            if page.cursor is None:
                payload.pop("cursor", None)
            return _json_response(request, payload)
        except (ValueError, ValidationError):
            return _memory_problem(request, 400, "validation_error", "Validation error")
        except StorageError as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def get_memory_entry(request: Request) -> Response:
        try:
            query, _ = _memory_query(request)
            record = await memory_service.get(request.path_params["entry_id"], query=query)
            dto = MemoryEntry.model_validate(_memory_entry(record))
            return _json_response(request, dto.model_dump(mode="json"))
        except MemoryNotFound:
            return _memory_problem(request, 404, "memory_not_found", "Memory entry not found")
        except (ValueError, ValidationError):
            return _memory_problem(request, 400, "validation_error", "Validation error")
        except StorageError as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def update_memory_entry_v2(request: Request) -> Response:
        try:
            body = await _memory_body(request, MemoryEntryPatchV2)
            fields = body.model_fields_set
            if not fields:
                raise ValueError("at least one field is required")
            if any(getattr(body, name) is None for name in fields):
                raise ValueError("null is invalid for supplied fields")
            result = await memory_service.update(
                request.path_params["entry_id"],
                text=body.text if "text" in fields else None,
                metadata=body.metadata if "metadata" in fields else None,
            )
            dto = MemoryEntry.model_validate(_memory_entry(result.record))
            headers = (
                {"Memory-Redacted-Kinds": ", ".join(result.redacted_kinds)}
                if result.redacted_kinds
                else None
            )
            return _json_response(request, dto.model_dump(mode="json"), headers=headers)
        except MemoryNotFound:
            return _memory_problem(request, 404, "memory_not_found", "Memory entry not found")
        except MemoryReadOnly:
            return _memory_problem(request, 409, "memory_read_only", "Memory entry is read-only")
        except (ValueError, ValidationError):
            return _memory_problem(request, 400, "validation_error", "Validation error")
        except StorageError as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def delete_memory_entry(request: Request) -> Response:
        try:
            await memory_service.delete(request.path_params["entry_id"])
            return Response(status_code=204)
        except MemoryNotFound:
            return _memory_problem(request, 404, "memory_not_found", "Memory entry not found")
        except MemoryReadOnly:
            return _memory_problem(request, 409, "memory_read_only", "Memory entry is read-only")
        except StorageError as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def search_memory_entries(request: Request) -> Response:
        try:
            query, limit = _memory_query(request, allow_exact_scope=True)
            text = request.query_params.get("q")
            if text is None:
                raise ValueError("q is required")
            records = await memory_service.search(text, limit, query=query)
            dto = MemorySearchResults(items=[_memory_entry(item) for item in records])
            return _json_response(request, dto.model_dump(mode="json"))
        except (ValueError, ValidationError):
            return _memory_problem(request, 400, "validation_error", "Validation error")
        except StorageError as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def get_memory_stats(request: Request) -> Response:
        try:
            stats = await memory_service.statistics()
            dto = MemoryStats.model_validate(stats)
            return _json_response(request, dto.model_dump(mode="json"))
        except (StorageError, ValidationError) as error:
            return _memory_problem(request, 500, "internal_error", "Internal error", error=error)

    async def get_system_config(request: Request) -> Response:
        """Protected effective startup configuration snapshot with provenance."""

        if system_config is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/not-found",
                title="Not found",
                status=404,
                code="not_found",
                detail="system configuration snapshot is not available.",
            )
        if managed_config_store is None:
            return _json_response(
                request,
                system_config.model_dump(
                    mode="json", exclude={"options": {"__all__": {"pending_value"}}}
                ),
            )
        try:
            etag, managed = await run_in_threadpool(managed_config_store.read)
            content = project_pending_config(system_config, managed_config_store.startup, managed)
        except (ConfigError, OSError, RecursionError) as error:
            _report_request_error(
                request,
                component="config",
                operation=_request_operation(request),
                error=error,
                kind="managed_configuration",
                status=500,
            )
            return _managed_config_problem(
                request, 500, "internal_error", "Managed configuration unavailable"
            )
        return _json_response(request, content, headers={"ETag": etag})

    async def patch_system_config(request: Request) -> Response:
        assert managed_config_store is not None
        if managed_config_store.read_only:
            return _managed_config_problem(
                request,
                403,
                "config_read_only",
                "Managed configuration is read-only",
                detail="Startup used --config-no-save.",
            )
        tags = request.headers.getlist("if-match")
        if not tags:
            return _managed_config_problem(
                request, 428, "config_precondition_required", "If-Match is required"
            )
        if (
            request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            != "application/json"
        ):
            return _managed_config_problem(
                request, 415, "unsupported_media_type", "Expected application/json"
            )
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > settings.max_request_bytes:
                return _managed_config_problem(
                    request, 413, "payload_too_large", "Request body exceeds the configured maximum"
                )
            body.extend(chunk)
        try:
            data = json.loads(body)
        except (ValueError, RecursionError):
            return _managed_config_problem(
                request,
                400,
                "validation_error",
                "Invalid configuration patch",
                errors=["configuration"],
            )
        try:
            result = await run_in_threadpool(
                managed_config_store.patch, ",".join(tags).strip(), data
            )
        except ManagedRevisionConflict:
            return _managed_config_problem(
                request, 412, "config_conflict", "Managed configuration revision did not match"
            )
        except ConfigOptionError as error:
            return _managed_config_problem(
                request,
                400,
                "validation_error",
                "Invalid configuration patch",
                errors=[error.option],
            )
        except (ConfigError, OSError, RecursionError) as error:
            _report_request_error(
                request,
                component="config",
                operation=_request_operation(request),
                error=error,
                kind="managed_configuration",
                status=500,
            )
            return _managed_config_problem(
                request, 500, "internal_error", "Managed configuration unavailable"
            )
        return _json_response(
            request,
            project_config_changes(managed_config_store.startup, result),
            headers={"ETag": result.etag},
        )

    async def get_system_config_sources(request: Request) -> Response:
        """Protected ordered startup configuration sources."""

        if system_config_sources is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/not-found",
                title="Not found",
                status=404,
                code="not_found",
                detail="system configuration sources are not available.",
            )
        dto = system_config_sources
        return _json_response(request, dto.model_dump(mode="json"))

    async def list_backends(request: Request) -> Response:
        configs = backend_configs or {
            backend_id: BackendConfig(id=backend_id, kind="", params={}) for backend_id in backends
        }
        return _json_response(
            request,
            {
                "backends": [
                    {
                        "id": c.id,
                        "kind": c.kind,
                        "model": c.params.get("model"),
                        **({"supports_model_catalog": True} if c.id in catalog_backend_ids else {}),
                    }
                    for c in configs.values()
                ]
            },
        )

    async def get_backend(request: Request) -> Response:
        backend_id = request.path_params["backend_id"]
        backend = backends.get(backend_id)
        if backend is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-not-found",
                title="Backend not found",
                status=404,
                code="backend_not_found",
                detail=f"No backend configured with id {backend_id!r}.",
            )
        config = backend_configs.get(backend_id) if backend_configs is not None else None
        return _json_response(
            request,
            {
                "id": backend_id,
                "kind": config.kind if config is not None else getattr(backend, "kind", ""),
                "model": (
                    config.params.get("model")
                    if config is not None
                    else getattr(backend, "model", None)
                ),
                **({"supports_model_catalog": True} if backend_id in catalog_backend_ids else {}),
            },
        )

    def _catalog_problem(request: Request, *, unavailable: bool) -> JSONResponse:
        code = (
            "backend_model_catalog_unavailable"
            if unavailable
            else "backend_model_catalog_bad_response"
        )
        status = 503 if unavailable else 502
        title = (
            "Backend model catalog unavailable" if unavailable else "Invalid backend model catalog"
        )
        return _problem_response(
            request,
            typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
            title=title,
            status=status,
            code=code,
            detail="The backend model catalog could not be read.",
        )

    async def _read_model_catalog(
        request: Request, backend_id: str
    ) -> tuple[tuple[str, ...] | None, Response | None]:
        config = effective_backend_configs.get(backend_id)
        if config is None:
            return None, _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-not-found",
                title="Backend not found",
                status=404,
                code="backend_not_found",
                detail=f"No backend configured with id {backend_id!r}.",
            )
        if backend_id not in catalog_backend_ids:
            return None, _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-model-catalog-unsupported",
                title="Backend model catalog unsupported",
                status=404,
                code="backend_model_catalog_unsupported",
                detail="This backend does not support model discovery.",
            )
        backend = backends.get(backend_id)
        if not config.enabled or backend is None:
            return None, _catalog_problem(request, unavailable=True)
        if not isinstance(backend, BackendModelCatalog):
            return None, _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-model-catalog-unsupported",
                title="Backend model catalog unsupported",
                status=404,
                code="backend_model_catalog_unsupported",
                detail="This backend does not support model discovery.",
            )
        try:
            return await backend.list_models(), None
        except BackendError as error:
            _report_request_error(
                request,
                component="inference",
                operation="model_catalog",
                error=error,
                status=error.status_code,
                backend_id=backend_id,
            )
            return None, _catalog_problem(
                request,
                unavailable=error.kind in {BackendErrorKind.UNAVAILABLE, BackendErrorKind.TIMEOUT},
            )
        except Exception as error:  # noqa: BLE001 - mapped to a safe 503
            _report_request_error(
                request,
                component="inference",
                operation="model_catalog",
                error=error,
                status=503,
                backend_id=backend_id,
            )
            return None, _catalog_problem(request, unavailable=True)

    async def list_backend_models(request: Request) -> Response:
        models, error = await _read_model_catalog(request, request.path_params["backend_id"])
        if error is not None:
            return error
        dto = BackendModelCatalogDto(models=[{"id": model_id} for model_id in models or ()])
        return _json_response(
            request,
            dto.model_dump(mode="json"),
            headers={"Cache-Control": "no-store"},
        )

    async def check_backend(request: Request) -> Response:
        backend_id = request.path_params["backend_id"]
        backend = backends.get(backend_id)
        if backend is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-not-found",
                title="Backend not found",
                status=404,
                code="backend_not_found",
                detail=f"No backend configured with id {backend_id!r}.",
            )
        status = await backend.check(load=False)
        return _json_response(request, {"ok": status.ok, "detail": status.detail})

    def _agent_validation_problem(request: Request, detail: str, errors: list[str]) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/validation-error",
            title="Validation error",
            status=400,
            code="validation_error",
            detail=detail,
            errors=errors,
        )

    def _agent_not_found_problem(request: Request, agent_id: str) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/agent-not-found",
            title="Agent not found",
            status=404,
            code="agent_not_found",
            detail=f"No agent exists with id {agent_id!r}.",
        )

    def _skill_problem(request: Request, error: Exception) -> JSONResponse:
        if isinstance(error, SkillNotFound):
            status, code, title = 404, "skill_not_found", "Skill not found"
        elif isinstance(error, SkillNameConflict):
            status, code, title = 409, "skill_name_conflict", "Skill name conflict"
        else:
            status, code, title = 409, "skill_in_use", "Skill is in use"
        return _problem_response(
            request,
            status=status,
            code=code,
            title=title,
            typ="https://aodev.dev/problems/" + code.replace("_", "-"),
            detail=title,
        )

    async def _managed_skill_json(skills: tuple[Skill, ...]) -> list[dict[str, object]]:
        if not skills:
            return []
        catalog = {skill.id: skill for skill in await store.list_skill_metadata()}
        catalog.update((skill.id, skill) for skill in skills)
        paths = managed_skill_paths(tuple(catalog.values()))
        results = []
        for skill in skills:
            mapped = {key: value for key, value in asdict(skill).items() if key != "files"}
            if skill.provenance is None:
                mapped.pop("provenance", None)
            mapped["skill_ref"] = paths[skill.id]
            results.append(mapped)
        return results

    def integration_json(entry: IntegrationView) -> dict[str, object]:
        return IntegrationDto(**asdict(entry)).model_dump(mode="json")

    async def list_integrations(request: Request) -> Response:
        assert integrations is not None
        return _json_response(
            request,
            [integration_json(entry) for entry in await integrations.list()],
            headers={"cache-control": "no-store"},
        )

    def integration_not_found(request: Request) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/integration-not-found",
            title="Integration not found",
            status=404,
            code="integration_not_found",
            detail="No integration is available with that ID.",
        )

    async def get_integration(request: Request) -> Response:
        assert integrations is not None
        try:
            entry = await integrations.get(request.path_params["integration_id"])
        except IntegrationNotFound:
            return integration_not_found(request)
        return _json_response(
            request, integration_json(entry), headers={"cache-control": "no-store"}
        )

    async def update_integration(request: Request) -> Response:
        assert integrations is not None
        integration_id = request.path_params["integration_id"]
        if integration_id not in integrations.ids:
            return integration_not_found(request)
        try:
            body = await request.json()
        except ValueError:
            return _agent_validation_problem(request, "invalid JSON body", [])
        try:
            patch = IntegrationPatch.model_validate(body, strict=True)
        except ValidationError as error:
            # Report fixed field names only. Unknown keys and validation inputs
            # can contain the credential supplied by the client.
            fields = sorted(
                {
                    str(item["loc"][0])
                    if item["loc"] and item["loc"][0] in IntegrationPatch.model_fields
                    else "body"
                    for item in error.errors(include_input=False)
                }
            )
            return _agent_validation_problem(request, "invalid integration patch", fields)
        if "skill_body" in patch.model_fields_set and "skill_id" in patch.model_fields_set:
            return _agent_validation_problem(
                request, "skill_body cannot be combined with skill_id", ["skill_body", "skill_id"]
            )
        try:
            entry = await integrations.patch(integration_id, patch.model_dump(exclude_unset=True))
        except IntegrationValidationError as error:
            return _agent_validation_problem(request, str(error), [error.field])
        except SkillNotFound:
            return _agent_validation_problem(request, "Skill reference is unknown", ["skill_id"])
        except CredentialUnavailable as error:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/integration-credential-unavailable",
                title="Integration credential unavailable",
                status=503,
                code="integration_credential_unavailable",
                detail=str(error),
            )
        return _json_response(
            request, integration_json(entry), headers={"cache-control": "no-store"}
        )

    async def validate_integration_selection(
        request: Request, payload: AgentCreate | AgentPatch
    ) -> JSONResponse | None:
        if "integration_ids" not in payload.model_fields_set:
            return None
        if integrations is None or payload.integration_ids is None:
            return _agent_validation_problem(
                request, "integration_ids requires integrations and an array", ["integration_ids"]
            )
        selected = [item.root for item in payload.integration_ids]
        known = set(integrations.ids)
        if mcp_service is not None:
            known.update(record.id for record in await mcp_service.store.list_mcp_integrations())
        if len(set(selected)) != len(selected) or any(item not in known for item in selected):
            return _agent_validation_problem(
                request, "integration_ids must contain unique known IDs", ["integration_ids"]
            )
        return None

    def validate_memory_tool_selection(
        request: Request, payload: AgentCreate | AgentPatch
    ) -> JSONResponse | None:
        if "memory_tools" not in payload.model_fields_set:
            return None
        if payload.memory_tools is None:
            return _agent_validation_problem(
                request, "memory_tools must be an array", ["memory_tools"]
            )
        selected = [item.value for item in payload.memory_tools]
        if len(set(selected)) != len(selected):
            return _agent_validation_problem(
                request, "memory_tools must contain unique names", ["memory_tools"]
            )
        return None

    def validate_memory_save_override(
        request: Request, payload: AgentCreate | AgentPatch
    ) -> JSONResponse | None:
        if not memory_save_supported and "memory_save_on_events" in payload.model_fields_set:
            return _agent_validation_problem(
                request,
                "memory_save_on_events is unavailable",
                ["memory_save_on_events"],
            )
        return None

    def validate_system_information_override(
        request: Request, payload: AgentCreate | AgentPatch
    ) -> JSONResponse | None:
        if (
            not system_information_supported
            and "system_information_enabled" in payload.model_fields_set
        ):
            return _agent_validation_problem(
                request,
                "system_information_enabled is unavailable",
                ["system_information_enabled"],
            )
        return None

    async def _delegation_update(
        request: Request,
        payload: AgentCreate | AgentPatch,
        agent_id: str,
    ) -> tuple[dict[str, object], JSONResponse | None]:
        if "delegation" not in payload.model_fields_set:
            return {}, None
        if not delegation_supported or payload.delegation is None:
            return {}, _agent_validation_problem(
                request, "delegation requires subagent-delegation and an object", ["delegation"]
            )
        settings = payload.delegation
        updates = settings.model_dump(exclude_unset=True)
        try:
            if "executors" in updates and settings.executors is not None:
                updates["executors"] = tuple(
                    DelegationExecutor(item.id, item.description.strip())
                    for item in settings.executors
                )
            if any(value is None for value in updates.values()):
                raise ValueError("delegation settings must not be null")
            checked = DelegationSettings(**updates)
            for executor in checked.executors:
                if executor.id == agent_id:
                    continue
                target = await store.get_agent(executor.id)
                if target.archived or not target.is_eligible_in_workspace(active_workspace_id):
                    raise AgentNotFound(executor.id)
        except AgentNotFound:
            return {}, _agent_validation_problem(
                request, "delegation executor is unavailable", ["delegation.executors"]
            )
        except ValueError as exc:
            return {}, _agent_validation_problem(request, str(exc), ["delegation"])
        return updates, None

    async def _agent_json(agents: tuple[Agent, ...]) -> list[dict[str, object]]:
        exclude = {"skill_refs", "settings"}
        if not delegation_supported:
            exclude.add("delegation")
        if not memory_save_supported:
            exclude.add("memory_save_on_events")
        if not system_information_supported:
            exclude.add("system_information_enabled")
        if integrations is None:
            exclude.add("integration_ids")
        if not skills_supported:
            return [
                agent_to_dto(agent).model_dump(mode="json", exclude=exclude) for agent in agents
            ]
        layered = role_api is not None and role_api.ready
        all_skills = (
            await store.list_skills() if layered or any(agent.skill_ids for agent in agents) else ()
        )
        managed = {skill.id: skill for skill in all_skills}
        paths = managed_skill_paths(all_skills)
        results = []
        defaults: dict[str | None, AgentSettingValues] = {}
        for agent in agents:
            settings = None
            if layered:
                if agent.workspace_id not in defaults:
                    defaults[agent.workspace_id] = await role_api.catalog.read(
                        agent.workspace_id, managed=all_skills
                    )
                agent, settings = agent_configuration(
                    agent, defaults[agent.workspace_id], all_skills
                )
            result = agent_to_dto(agent).model_dump(mode="json", exclude=exclude)
            result["skill_refs"] = [
                attachment_path(item, managed, paths)
                for item in agent.ordered_skill_attachments
                if item.managed_id is None or item.managed_id in managed
            ]
            if settings is not None:
                result["settings"] = settings
            results.append(result)
        return results

    def _layered_request(request: Request, payload: AgentCreate | AgentPatch, body: Any):
        if "settings" not in payload.model_fields_set:
            return None, None
        if role_api is None or not role_api.ready or payload.settings is None:
            return None, _agent_validation_problem(
                request, "Invalid or unavailable settings", ["settings"]
            )
        if LEGACY_FIELDS & payload.model_fields_set:
            return None, _agent_validation_problem(
                request,
                "Layered settings cannot be combined with legacy capability selections",
                ["settings"],
            )
        try:
            validate_executor_leaves(body["settings"])
        except ValueError as exc:
            return None, _agent_validation_problem(request, str(exc), ["settings.overrides"])
        return dump_role_dto(payload.settings), None

    async def _skill_payload(
        request: Request, *, patch: bool = False
    ) -> SkillCreate | SkillPatch | JSONResponse:
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            return _agent_validation_problem(request, "invalid JSON body", ["body"])
        model = SkillPatch if patch else SkillCreate
        try:
            payload = model.model_validate(body, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {".".join(str(part) for part in error["loc"]) or "body" for error in exc.errors()}
            )
            return _agent_validation_problem(request, "invalid skill request", errors)
        errors = [
            field
            for field in ("name", "description", "body")
            if field in payload.model_fields_set and getattr(payload, field) is None
        ]
        for field in ("name", "description"):
            value = getattr(payload, field)
            if value is not None and not value.strip():
                errors.append(field)
        if errors:
            return _agent_validation_problem(request, "invalid skill fields", sorted(set(errors)))
        return payload

    async def create_skill(request: Request) -> Response:
        payload = await _skill_payload(request)
        if isinstance(payload, JSONResponse):
            return payload
        skill = Skill(id=ids.new_id(), **payload.model_dump())
        try:
            created = await store.create_managed_skill(skill)
        except (SkillNotFound, SkillConflict) as exc:
            return _skill_problem(request, exc)
        (result,) = await _managed_skill_json((created,))
        return _json_response(
            request,
            result,
            status=201,
            headers={"location": f"/v1/skills/{created.id}"},
        )

    async def list_skills(request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return _agent_validation_problem(request, "Unsupported catalog sort", ["sort"])
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            return _agent_validation_problem(request, "limit must be an integer", ["limit"])
        if not 1 <= limit <= 200:
            return _agent_validation_problem(request, "limit must be between 1 and 200", ["limit"])
        try:
            page = await store.list_skills_page(
                limit=limit, cursor=request.query_params.get("cursor"), sort=sort
            )
        except CatalogCursorNotFound as exc:
            return _agent_validation_problem(request, str(exc), ["cursor"])
        return _json_response(
            request, {"items": await _managed_skill_json(page.items), "next_cursor": page.cursor}
        )

    async def list_disk_skills(request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return _agent_validation_problem(request, "Unsupported catalog sort", ["sort"])
        include_value = request.query_params.get("include_built_in", "false")
        if include_value not in {"true", "false"}:
            return _agent_validation_problem(
                request, "include_built_in must be a boolean", ["include_built_in"]
            )
        include_built_in = include_value == "true"
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            return _agent_validation_problem(request, "limit must be an integer", ["limit"])
        if not 1 <= limit <= 200:
            return _agent_validation_problem(request, "limit must be between 1 and 200", ["limit"])
        cursor = request.query_params.get("cursor")
        ordered = sorted(
            (item for item in disk_skills_catalog if include_built_in or item.origin != "built-in"),
            key=lambda item: item.id,
        )
        if sort == "name":
            try:
                sorted_page = name_page(
                    ordered,
                    limit,
                    cursor,
                    identity=lambda item: item.id,
                    name=lambda item: item.name,
                )
            except CatalogCursorNotFound as exc:
                return _agent_validation_problem(request, str(exc), ["cursor"])
            items = [
                DiskSkillDto(**asdict(item)).model_dump(mode="json", exclude_none=True)
                for item in sorted_page.items
            ]
            return _json_response(request, {"items": items, "next_cursor": sorted_page.cursor})
        remaining = [item for item in ordered if cursor is None or item.id > cursor]
        page = remaining[: limit + 1]
        items = [
            DiskSkillDto(**asdict(item)).model_dump(mode="json", exclude_none=True)
            for item in page[:limit]
        ]
        next_cursor = page[limit - 1].id if len(page) > limit else None
        return _json_response(request, {"items": items, "next_cursor": next_cursor})

    async def list_skill_catalog(request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return _agent_validation_problem(request, "Unsupported catalog sort", ["sort"])
        assert active_workspace_id is not None and project_workspace_root is not None
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            return _agent_validation_problem(request, "limit must be an integer", ["limit"])
        if not 1 <= limit <= 200:
            return _agent_validation_problem(request, "limit must be between 1 and 200", ["limit"])
        project_id = request.query_params.get("project_id")
        agent_id = request.query_params.get("agent_id")
        cursor = request.query_params.get("cursor")
        include_value = request.query_params.get("include_built_in", "false")
        if include_value not in {"true", "false"}:
            return _agent_validation_problem(
                request, "include_built_in must be a boolean", ["include_built_in"]
            )
        include_built_in = include_value == "true"
        for field, value in (
            ("project_id", project_id),
            ("agent_id", agent_id),
            ("cursor", cursor),
        ):
            if value is not None and not _OPAQUE_ID.fullmatch(value):
                return _agent_validation_problem(request, f"invalid {field}", [field])

        if agent_id is not None:
            try:
                agent = await store.get_agent(agent_id)
            except AgentNotFound:
                return _agent_not_found_problem(request, agent_id)
            if not agent.is_eligible_in_workspace(active_workspace_id):
                return _agent_not_found_problem(request, agent_id)

        if project_id is None:
            projects = tuple(
                project
                for project in await store.list_projects()
                if project.workspace_id == active_workspace_id
            )
        else:
            try:
                projects = (await store.get_project(project_id, workspace_id=active_workspace_id),)
            except ProjectNotFound:
                return _project_problem(request, 404, "project_not_found", "Project not found")

        disk = await run_in_threadpool(
            discover_catalog_skills,
            active_workspace_id,
            project_workspace_root,
            projects,
            built_in_roots=built_in_skill_roots if include_built_in else (),
        )
        try:
            page = catalog_page(
                await store.list_skill_metadata(),
                disk,
                limit=limit,
                cursor=cursor,
                sort=sort,
            )
        except CatalogCursorNotFound as exc:
            return _agent_validation_problem(request, str(exc), ["cursor"])
        return _json_response(request, page.model_dump(mode="json", exclude_unset=True))

    def _install_problem(
        request: Request, status: int, code: str, title: str, detail: str | None = None
    ) -> JSONResponse:
        return _problem_response(
            request,
            typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
            title=title,
            status=status,
            code=code,
            detail=detail,
        )

    async def _publish_install(preview: InstallPreview, action: str) -> dict[str, object]:
        bundle = preview.bundle
        target = preview.target
        if target.workspace_id is None:
            expected = preview.destination.expected_skill
            skill = Skill(
                id=expected.id if expected is not None else ids.new_id(),
                name=bundle.name,
                description=bundle.description,
                body=bundle.body,
                project_label=expected.project_label if expected is not None else None,
                files=tuple(
                    SkillFile(item.path, item.content.decode("utf-8"))
                    for item in bundle.files
                    if item.path != "SKILL.md"
                ),
                provenance=SkillProvenance(bundle.source_url, bundle.commit),
            )
            try:
                saved = await store.install_managed_skill(skill, expected=expected)
            except (SkillConflict, SkillNameConflict) as exc:
                raise DestinationChanged(
                    "The managed Skills changed. Review the installation again."
                ) from exc
            (mapped,) = await _managed_skill_json((saved,))
            return {"kind": "system", "skill": mapped}

        if (
            target.workspace_id != active_workspace_id
            or workspace_root is None
            or not workspace_install_eligible(workspace_root, active_workspace_id)
        ):
            raise DestinationChanged("The active workspace is no longer eligible for installation.")
        destination = WorkspaceSkillDestination(workspace_root, target.workspace_id)
        try:
            installed = await destination.publish(preview, action)
            replaced_id = preview.destination.matches[0].id if preview.destination.matches else None
            updated_catalog = publish_workspace_catalog_entry(
                tuple(disk_skills_catalog),
                workspace_root=workspace_root,
                workspace_id=target.workspace_id,
                source=installed.source,
                package_path=installed.path,
                replaced_id=replaced_id,
            )
        except (OSError, ValueError) as exc:
            if isinstance(exc, DestinationChanged):
                raise
            raise DestinationChanged("The workspace Skill could not be published safely.") from exc
        disk_skills_catalog[:] = updated_catalog
        disk_skill_paths.clear()
        disk_skill_paths.update(
            item.skill_ref for item in disk_skills_catalog if item.skill_ref is not None
        )
        installed_ref = str(SkillRef(installed.skill.name.strip(), target.workspace_id))
        metadata = next(item for item in updated_catalog if item.skill_ref == installed_ref)
        return {
            "kind": "workspace",
            "skill": DiskSkillDto(**asdict(metadata)).model_dump(mode="json", exclude_none=True),
        }

    install_previews = PreviewRegistry(_publish_install)

    async def list_skill_install_targets(request: Request) -> Response:
        items: list[dict[str, object]] = [
            SkillInstallSystemOption(kind="system", label="System Skills").model_dump(mode="json")
        ]
        if workspace_install_supported:
            items.append(
                SkillInstallWorkspaceOption(
                    kind="workspace", workspace_id=active_workspace_id, label=workspace_root.name
                ).model_dump(mode="json")
            )
        dto = SkillInstallTargets(items=items)
        return _json_response(request, dto.model_dump(mode="json"))

    async def create_skill_install_preview(request: Request) -> Response:
        try:
            body = await request.json()
            payload = SkillInstallPreviewCreate.model_validate(body, strict=True)
        except (ValueError, UnicodeDecodeError, ValidationError) as exc:
            errors = []
            if isinstance(exc, ValidationError):
                errors = sorted(
                    {".".join(str(part) for part in item["loc"]) for item in exc.errors()}
                )
            return _agent_validation_problem(
                request, "invalid Skill installation preview", errors or ["body"]
            )
        selected = payload.target.root
        workspace_id = selected.workspace_id if selected.kind == "workspace" else None
        if selected.kind == "workspace" and (
            workspace_id != active_workspace_id
            or workspace_root is None
            or not workspace_install_eligible(workspace_root, active_workspace_id)
        ):
            return _agent_validation_problem(
                request, "workspace target is not available", ["target"]
            )
        try:
            bundle = await load_skill_bundle(install_source, payload.source_url)
        except UnsupportedSkillLink as exc:
            # The contract documents 400 as validation_error for this
            # operation; skill_install_invalid_source is reserved for 422.
            return _agent_validation_problem(request, str(exc), ["source_url"])
        except InvalidSkillSource as exc:
            return _install_problem(
                request, 422, "skill_install_invalid_source", "Invalid Skill source", str(exc)
            )
        except SkillSourceTimeout as exc:
            _report_request_error(
                request,
                component="skills",
                operation="preview",
                error=exc,
                status=504,
            )
            return _install_problem(
                request, 504, "skill_install_source_timeout", "GitHub request timed out", str(exc)
            )
        except SkillSourceUnavailable as exc:
            _report_request_error(
                request,
                component="skills",
                operation="preview",
                error=exc,
                status=502,
            )
            return _install_problem(
                request,
                502,
                "skill_install_source_unavailable",
                "GitHub source unavailable",
                str(exc),
            )
        if workspace_id is None:
            matches = tuple(
                skill
                for skill in await store.list_skills()
                if skill.name.strip() == bundle.name.strip()
            )
            exact = matches[0] if len(matches) == 1 else None
            review = DestinationReview(
                revision="managed",
                files_to_write=(
                    "SKILL.md",
                    *(item.path for item in bundle.files if item.path != "SKILL.md"),
                ),
                matches=tuple(NameMatch(skill.id, skill.name) for skill in matches),
                replaceable=exact is not None,
                expected_skill=exact,
            )
        else:
            try:
                review = await WorkspaceSkillDestination(workspace_root, workspace_id).review(
                    bundle
                )
            except DestinationChanged as exc:
                return _install_problem(
                    request, 409, "skill_install_conflict", "Installation conflict", str(exc)
                )
        target = InstallTarget(workspace_id)
        try:
            preview = install_previews.create(_viewer_author(), target, bundle, review)
        except PreviewLimitExceeded:
            logger.warning("Skill installation preview capacity was reached")
            return _install_problem(
                request, 503, "skill_install_source_unavailable", "Skill installation is busy"
            )
        conflict = None
        if review.matches:
            conflict = {
                "replaceable": review.replaceable,
                "matches": [asdict(item) for item in review.matches],
                "affected_paths": list(review.affected_paths),
            }
        target_data = (
            {"kind": "workspace", "workspace_id": workspace_id}
            if workspace_id
            else {"kind": "system"}
        )
        dto = SkillInstallPreviewDto.model_validate(
            {
                "id": preview.id,
                "expires_at": preview.expires_at,
                "target": target_data,
                "provenance": {"source_url": bundle.source_url, "commit": bundle.commit},
                "name": bundle.name,
                "description": bundle.description,
                "body": bundle.body,
                "files": list(review.files_to_write),
                "warnings": [
                    {"reference": item.reference, "reason": item.reason} for item in bundle.warnings
                ],
                "conflict": conflict,
            }
        )
        return _json_response(request, dto.model_dump(mode="json", exclude_none=True), status=201)

    async def confirm_skill_install_preview(request: Request) -> Response:
        try:
            body = await request.json()
            payload = SkillInstallConfirm.model_validate(body, strict=True)
        except (ValueError, UnicodeDecodeError, ValidationError):
            return _agent_validation_problem(
                request, "invalid Skill installation decision", ["body"]
            )
        try:
            result = await install_previews.confirm(
                _viewer_author(), request.path_params["preview_id"], payload.root.action
            )
        except PreviewNotFound:
            return _install_problem(
                request, 404, "skill_install_preview_not_found", "Preview not found"
            )
        except PreviewGone:
            return _install_problem(
                request, 410, "skill_install_preview_gone", "Preview expired or cancelled"
            )
        except (PreviewConflict, DestinationChanged) as exc:
            return _install_problem(
                request, 409, "skill_install_conflict", "Installation conflict", str(exc)
            )
        return _json_response(
            request,
            SkillInstallResultDto.model_validate(result).model_dump(mode="json", exclude_none=True),
        )

    async def cancel_skill_install_preview(request: Request) -> Response:
        try:
            install_previews.cancel(_viewer_author(), request.path_params["preview_id"])
        except PreviewNotFound:
            return _install_problem(
                request, 404, "skill_install_preview_not_found", "Preview not found"
            )
        except PreviewGone:
            return _install_problem(
                request, 410, "skill_install_preview_gone", "Preview expired or cancelled"
            )
        except PreviewConflict as exc:
            return _install_problem(
                request, 409, "skill_install_conflict", "Installation conflict", str(exc)
            )
        return Response(status_code=204)

    async def get_skill(request: Request) -> Response:
        try:
            skill = await store.get_skill(request.path_params["skill_id"])
        except SkillNotFound as exc:
            return _skill_problem(request, exc)
        (result,) = await _managed_skill_json((skill,))
        return _json_response(request, result)

    async def update_skill(request: Request) -> Response:
        payload = await _skill_payload(request, patch=True)
        if isinstance(payload, JSONResponse):
            return payload
        updates = payload.model_dump(exclude_unset=True)
        try:
            skill = await store.patch_skill(
                request.path_params["skill_id"], lambda current: replace(current, **updates)
            )
        except (SkillNotFound, SkillConflict) as exc:
            return _skill_problem(request, exc)
        (result,) = await _managed_skill_json((skill,))
        return _json_response(request, result)

    async def delete_skill(request: Request) -> Response:
        try:
            await store.delete_skill(request.path_params["skill_id"])
        except (SkillNotFound, SkillConflict) as exc:
            return _skill_problem(request, exc)
        return Response(status_code=204)

    def validate_agent_workspace(request: Request, workspace_id: str | None) -> Response | None:
        if workspace_id is not None and workspace_id != active_workspace_id:
            return _agent_validation_problem(
                request, "workspace_id must match the active workspace", ["workspace_id"]
            )
        return None

    async def _attachment_resolver(
        payload: AgentCreate | AgentPatch,
    ) -> ResolveSkillAttachments | None:
        if "skill_refs" not in payload.model_fields_set:
            return None
        if not skills_supported:
            raise InvalidSkillAttachment("skill_refs requires the skill-references capability")
        if "skill_ids" in payload.model_fields_set:
            raise InvalidSkillAttachment("Use one attachment field per request")
        if payload.skill_refs is None:
            raise InvalidSkillAttachment("skill_refs must not be null")
        try:
            refs = tuple(SkillRef.parse(item.root) for item in payload.skill_refs)
        except ValueError as exc:
            raise InvalidSkillAttachment(str(exc)) from None
        if len(refs) != len(set(refs)):
            raise InvalidSkillAttachment("skill_refs must be unique")

        live_paths: set[str] = set()
        if skill_catalog_supported:
            assert active_workspace_id is not None and project_workspace_root is not None
            scopes = {
                ref.project_id
                for ref in refs
                if ref.workspace_id == active_workspace_id and str(ref) not in disk_skill_paths
            }
            projects = []
            for project_id in scopes - {None}:
                assert project_id is not None
                try:
                    projects.append(
                        await store.get_project(project_id, workspace_id=active_workspace_id)
                    )
                except ProjectNotFound:
                    # A missing source remains retainable through the agent's stored references.
                    continue
            if projects or None in scopes:
                entries = await run_in_threadpool(
                    discover_catalog_skills,
                    active_workspace_id,
                    project_workspace_root,
                    tuple(projects),
                    include_workspace=None in scopes,
                )
                live_paths = {entry.skill_ref for entry in entries}

        def resolve(agent: Agent, skills: tuple[Skill, ...]) -> Agent:
            workspace = (
                payload.workspace_id
                if "workspace_id" in payload.model_fields_set
                else agent.workspace_id
            )
            return resolve_skill_attachments(
                agent, skills, refs, disk_skill_paths | live_paths, workspace
            )

        return resolve

    async def retire_memory_permission_write(request: Request) -> Response:
        replacement = request.url.path.replace("/v1/", "/v2/", 1)
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/memory-permissions-version-retired",
            title="Memory permissions version retired",
            status=410,
            code="memory_permissions_version_retired",
            detail=f"Use {request.method} {replacement}.",
        )

    async def create_agent(request: Request) -> Response:
        try:
            body = await request.json()
        except Exception:
            return _agent_validation_problem(request, "invalid JSON body", [])
        try:
            if isinstance(body, dict) and isinstance(body.get("memory_tools"), list):
                body = {
                    **body,
                    "memory_tools": [
                        next(
                            (tool for tool in CreateMemoryTool if tool.value == item),
                            item,
                        )
                        if isinstance(item, str)
                        else item
                        for item in body["memory_tools"]
                    ],
                }
            if isinstance(body, dict) and "settings" in body:
                payload = AgentCreate.model_validate_json(await request.body(), strict=True)
            else:
                payload = AgentCreate.model_validate(body, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {
                    ".".join(str(part) for part in error["loc"] if part not in ("body", "root"))
                    or "body"
                    for error in exc.errors()
                }
            )
            return _agent_validation_problem(request, "invalid agent request", errors)
        layered, error = _layered_request(request, payload, body)
        if error is not None:
            return error
        if (error := validate_agent_workspace(request, payload.workspace_id)) is not None:
            return error
        if (error := await validate_integration_selection(request, payload)) is not None:
            return error
        if (error := validate_memory_tool_selection(request, payload)) is not None:
            return error
        if (error := validate_memory_save_override(request, payload)) is not None:
            return error
        if (error := validate_system_information_override(request, payload)) is not None:
            return error
        for field in ("system_prompt", "max_steps", "skill_ids", "system_information_enabled"):
            if field in payload.model_fields_set and getattr(payload, field) is None:
                return _agent_validation_problem(request, f"{field} must not be null", [field])
        if payload.skill_ids is not None and len({item.root for item in payload.skill_ids}) != len(
            payload.skill_ids
        ):
            return _agent_validation_problem(request, "skill_ids must be unique", ["skill_ids"])
        try:
            resolve_attachments = await _attachment_resolver(payload)
        except InvalidSkillAttachment as exc:
            return _agent_validation_problem(request, str(exc), ["skill_refs"])
        if payload.backend_id not in effective_backend_configs:
            return _agent_validation_problem(
                request, "backend_id is not a configured backend", ["backend_id"]
            )
        if payload.model is not None and not payload.model.strip():
            return _agent_validation_problem(request, "model must not be blank", ["model"])
        if payload.model is not None:
            binding = backend_bindings.get(payload.backend_id)
            backend_kind = effective_backend_configs[payload.backend_id].kind
            if payload.model != binding and backend_kind != "llamacpp":
                if payload.backend_id not in catalog_backend_ids:
                    return _agent_validation_problem(
                        request,
                        "model does not match the backend's configured binding",
                        ["model"],
                    )
                else:
                    models, error = await _read_model_catalog(request, payload.backend_id)
                    if error is not None:
                        return error
                    if payload.model not in (models or ()):
                        return _agent_validation_problem(
                            request, "model is not present in the backend's catalog", ["model"]
                        )
        agent_id = ids.new_id()
        delegation, error = await _delegation_update(request, payload, agent_id)
        if error is not None:
            return error
        agent = Agent(
            id=agent_id,
            name=payload.name.strip(),
            backend_id=payload.backend_id,
            model=payload.model,
            system_prompt=payload.system_prompt if payload.system_prompt is not None else "",
            max_steps=payload.max_steps if payload.max_steps is not None else 100,
            skill_ids=tuple(item.root for item in (payload.skill_ids or ())),
            workspace_id=payload.workspace_id,
            integration_ids=tuple(item.root for item in (payload.integration_ids or ())),
            memory_tools=(
                tuple(permission.value for permission in MemoryPermission)
                if payload.memory_tools is None
                else tuple(item.value for item in payload.memory_tools)
            ),
            memory_save_on_events=payload.memory_save_on_events,
            system_information_enabled=payload.system_information_enabled is True,
            delegation=DelegationSettings(**delegation),
        )
        try:
            resolver = resolve_attachments
            if layered is not None:

                def resolve_create(value: Agent, skills: tuple[Skill, ...]) -> Agent:
                    keys = SkillSettingKeys.from_skills(skills)
                    return replace(
                        value, role_settings=apply_settings(AgentRoleSettings(), layered, keys)
                    )

                resolver = resolve_create
            if resolver is None:
                created = await store.create_agent(agent)
            else:
                created = await store.create_agent(agent, resolve_attachments=resolver)
        except SkillNotFound as exc:
            return _skill_problem(request, exc)
        except McpRecordNotFound:
            return _agent_validation_problem(request, "Unknown integration", ["integration_ids"])
        except ROLE_ERRORS as exc:
            return role_api.role_problem(request, exc)
        except InvalidSkillAttachment as exc:
            return _agent_validation_problem(request, str(exc), ["skill_refs"])
        except AgentNameConflict:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/agent-name-conflict",
                title="Agent name conflict",
                status=409,
                code="agent_name_conflict",
                detail="Another active agent already uses this name.",
            )
        except (ValueError, TypeError) as exc:
            if layered is None:
                raise
            return _agent_validation_problem(request, str(exc), ["settings"])
        (result,) = await _agent_json((created,))
        return _json_response(
            request,
            result,
            status=201,
            headers={"location": f"/v1/agents/{created.id}"},
        )

    async def list_agents_route(request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return _agent_validation_problem(request, "Unsupported catalog sort", ["sort"])
        try:
            limit = int(request.query_params.get("limit", 50))
        except ValueError:
            return _agent_validation_problem(request, "limit must be an integer", ["limit"])
        if not 1 <= limit <= 200:
            return _agent_validation_problem(request, "limit must be between 1 and 200", ["limit"])
        cursor = request.query_params.get("cursor")
        try:
            page = await store.list_agents(
                limit=limit, cursor=cursor, workspace_id=active_workspace_id, sort=sort
            )
        except CatalogCursorNotFound as exc:
            return _agent_validation_problem(request, str(exc), ["cursor"])
        items = await _agent_json(page.items)
        return _json_response(request, {"items": items, "next_cursor": page.cursor})

    async def get_agent(request: Request) -> Response:
        agent_id = request.path_params["agent_id"]
        try:
            agent = await store.get_agent(agent_id)
        except AgentNotFound:
            return _agent_not_found_problem(request, agent_id)
        (result,) = await _agent_json((agent,))
        return _json_response(request, result)

    async def update_agent(request: Request) -> Response:
        agent_id = request.path_params["agent_id"]
        try:
            body = await request.json()
        except Exception:
            return _agent_validation_problem(request, "invalid JSON body", [])
        try:
            if isinstance(body, dict) and isinstance(body.get("memory_tools"), list):
                body = {
                    **body,
                    "memory_tools": [
                        next(
                            (tool for tool in PatchMemoryTool if tool.value == item),
                            item,
                        )
                        if isinstance(item, str)
                        else item
                        for item in body["memory_tools"]
                    ],
                }
            if isinstance(body, dict) and "settings" in body:
                patch = AgentPatch.model_validate_json(await request.body(), strict=True)
            else:
                patch = AgentPatch.model_validate(body, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {
                    ".".join(str(part) for part in error["loc"] if part not in ("body", "root"))
                    or "body"
                    for error in exc.errors()
                }
            )
            return _agent_validation_problem(request, "invalid agent patch", errors)
        layered, error = _layered_request(request, patch, body)
        if error is not None:
            return error
        if (error := validate_agent_workspace(request, patch.workspace_id)) is not None:
            return error
        if (error := await validate_integration_selection(request, patch)) is not None:
            return error
        if (error := validate_memory_tool_selection(request, patch)) is not None:
            return error
        if (error := validate_memory_save_override(request, patch)) is not None:
            return error
        if (error := validate_system_information_override(request, patch)) is not None:
            return error
        delegation, error = await _delegation_update(request, patch, agent_id)
        if error is not None:
            return error
        for field in (
            "name",
            "backend_id",
            "system_prompt",
            "max_steps",
            "skill_ids",
            "system_information_enabled",
        ):
            if field in patch.model_fields_set and getattr(patch, field) is None:
                return _agent_validation_problem(request, f"{field} must not be null", [field])

        if patch.skill_ids is not None and len({item.root for item in patch.skill_ids}) != len(
            patch.skill_ids
        ):
            return _agent_validation_problem(request, "skill_ids must be unique", ["skill_ids"])
        if (
            "model" in patch.model_fields_set
            and patch.model is not None
            and not patch.model.strip()
        ):
            return _agent_validation_problem(request, "model must not be blank", ["model"])
        try:
            resolve_attachments = await _attachment_resolver(patch)
        except InvalidSkillAttachment as exc:
            return _agent_validation_problem(request, str(exc), ["skill_refs"])

        try:
            before = await store.get_agent(agent_id)
        except AgentNotFound:
            return _agent_not_found_problem(request, agent_id)
        validation_pair: tuple[str, str] | None = None
        validation_models: tuple[str, ...] | None = None
        resulting_backend = (
            patch.backend_id if "backend_id" in patch.model_fields_set else before.backend_id
        )
        if resulting_backend not in effective_backend_configs:
            return _agent_validation_problem(
                request, "backend_id is not a configured backend", ["backend_id"]
            )
        changes_binding = (
            "model" in patch.model_fields_set
            and patch.model is not None
            and (resulting_backend != before.backend_id or patch.model != before.model)
        )
        if changes_binding and patch.model != backend_bindings.get(resulting_backend):
            if (
                effective_backend_configs[resulting_backend].kind != "llamacpp"
                and resulting_backend not in catalog_backend_ids
            ):
                return _agent_validation_problem(
                    request, "model does not match the backend's configured binding", ["model"]
                )
            if resulting_backend in catalog_backend_ids:
                validation_models, error = await _read_model_catalog(request, resulting_backend)
                if error is not None:
                    return error
                if patch.model not in (validation_models or ()):
                    return _agent_validation_problem(
                        request, "model is not present in the backend's catalog", ["model"]
                    )
                validation_pair = (resulting_backend, patch.model)
            elif effective_backend_configs[resulting_backend].kind == "llamacpp":
                validation_pair = (resulting_backend, patch.model)

        role_write = (
            role_api is not None
            and role_api.ready
            and (layered is not None or bool(LEGACY_FIELDS & patch.model_fields_set))
        )
        defaults = None
        patch_workspace = (
            patch.workspace_id if "workspace_id" in patch.model_fields_set else before.workspace_id
        )
        if role_write:
            defaults = await role_api.catalog.read(patch_workspace)

        def apply_patch(current: Agent, skills: tuple[Skill, ...] = ()) -> Agent:
            resulting_backend = (
                patch.backend_id if "backend_id" in patch.model_fields_set else current.backend_id
            )
            if (
                "backend_id" in patch.model_fields_set
                and resulting_backend not in effective_backend_configs
            ):
                raise _AgentPatchValidationError(
                    "backend_id", "backend_id is not a configured backend"
                )
            if validation_pair is not None:
                current_resulting_backend = (
                    patch.backend_id
                    if "backend_id" in patch.model_fields_set
                    else current.backend_id
                )
                if (
                    current.backend_id != before.backend_id
                    or current.model != before.model
                    or (current_resulting_backend, patch.model) != validation_pair
                ):
                    raise _AgentPatchValidationError(
                        "agent_model_binding_conflict",
                        "Agent backend or model changed during catalog validation.",
                    )
                if validation_models is not None and patch.model not in validation_models:
                    raise _AgentPatchValidationError(
                        "model", "model is not present in the backend's catalog"
                    )
            if (
                "model" in patch.model_fields_set
                and patch.model is not None
                # The model is only unconfirmed when catalog validation above
                # did not approve it and it differs from the stored model the
                # patch retains; otherwise its existing binding stands.
                and validation_pair is None
                and patch.model != before.model
            ):
                binding = backend_bindings.get(resulting_backend)
                if effective_backend_configs[resulting_backend].kind != "llamacpp" and (
                    binding is None or patch.model != binding
                ):
                    raise _AgentPatchValidationError(
                        "model", "model does not match the backend's configured binding"
                    )
            updates: dict[str, object] = {}
            if "name" in patch.model_fields_set:
                updates["name"] = patch.name.strip()
            if "backend_id" in patch.model_fields_set:
                updates["backend_id"] = patch.backend_id
            if "model" in patch.model_fields_set:
                updates["model"] = patch.model
            if "system_prompt" in patch.model_fields_set:
                updates["system_prompt"] = patch.system_prompt
            if "max_steps" in patch.model_fields_set:
                updates["max_steps"] = patch.max_steps
            if patch.integration_ids is not None:
                updates["integration_ids"] = tuple(item.root for item in patch.integration_ids)
            if "memory_save_on_events" in patch.model_fields_set:
                updates["memory_save_on_events"] = patch.memory_save_on_events
            if "system_information_enabled" in patch.model_fields_set:
                updates["system_information_enabled"] = patch.system_information_enabled
            if patch.memory_tools is not None:
                updates["memory_tools"] = tuple(item.value for item in patch.memory_tools)
            if delegation:
                updates["delegation"] = replace(current.delegation, **delegation)
            if patch.skill_ids is not None:
                current = replace_managed_attachments(
                    current, tuple(item.root for item in patch.skill_ids)
                )
            if "workspace_id" in patch.model_fields_set:
                updates["workspace_id"] = patch.workspace_id
                if patch.workspace_id is not None and any(
                    item.workspace_id not in (None, patch.workspace_id)
                    for item in current.ordered_skill_attachments
                ):
                    raise _AgentPatchValidationError(
                        "workspace_id",
                        "Retained Skill references are outside the resulting workspace",
                    )
            updated = replace(current, **updates)
            if defaults is None or (current.role_settings is None and layered is None):
                return updated
            if updated.workspace_id != patch_workspace:
                raise _AgentPatchValidationError(
                    "agent_model_binding_conflict",
                    "Workspace binding changed during catalog validation.",
                )
            keys = SkillSettingKeys.from_skills(skills)
            existing = current.role_settings or legacy_agent_settings(current, defaults, keys)
            settings = (
                apply_settings(existing, layered, keys)
                if layered is not None
                else legacy_patch_settings(
                    current, updated, existing, defaults, keys, patch.model_fields_set, delegation
                )
            )
            return replace(updated, role_settings=settings)

        try:
            if role_write:

                def resolve_patch(current: Agent, skills: tuple[Skill, ...]) -> Agent:
                    if resolve_attachments is not None:
                        current = resolve_attachments(current, skills)
                    return apply_patch(current, skills)

                updated = await store.patch_agent(
                    agent_id, lambda agent: agent, resolve_attachments=resolve_patch
                )
            elif resolve_attachments is None:
                updated = await store.patch_agent(agent_id, apply_patch)
            else:
                updated = await store.patch_agent(
                    agent_id, apply_patch, resolve_attachments=resolve_attachments
                )
        except SkillNotFound as exc:
            return _skill_problem(request, exc)
        except McpRecordNotFound:
            return _agent_validation_problem(request, "Unknown integration", ["integration_ids"])
        except ROLE_ERRORS as exc:
            return role_api.role_problem(request, exc)
        except InvalidSkillAttachment as exc:
            return _agent_validation_problem(request, str(exc), ["skill_refs"])
        except _AgentPatchValidationError as error:
            if error.field == "agent_model_binding_conflict":
                return _problem_response(
                    request,
                    typ="https://aodev.dev/problems/agent-model-binding-conflict",
                    title="Agent model binding conflict",
                    status=409,
                    code="agent_model_binding_conflict",
                    detail=error.detail,
                )
            return _agent_validation_problem(request, error.detail, [error.field])
        except AgentArchived:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/agent-archived",
                title="Agent archived",
                status=409,
                code="agent_archived",
                detail=f"Agent {agent_id!r} is archived.",
            )
        except AgentNameConflict:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/agent-name-conflict",
                title="Agent name conflict",
                status=409,
                code="agent_name_conflict",
                detail="Another active agent already uses this name.",
            )
        except AgentNotFound:
            return _agent_not_found_problem(request, agent_id)
        except (ValueError, TypeError) as exc:
            if layered is None:
                raise
            return _agent_validation_problem(request, str(exc), ["settings"])
        (result,) = await _agent_json((updated,))
        return _json_response(request, result)

    async def archive_agent(request: Request) -> Response:
        agent_id = request.path_params["agent_id"]
        try:
            archived = await store.archive_agent(agent_id)
        except AgentNotFound:
            return _agent_not_found_problem(request, agent_id)
        (result,) = await _agent_json((archived,))
        return _json_response(request, result)

    def _project_problem(request: Request, status: int, code: str, title: str) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/" + code.replace("_", "-"),
            title=title,
            status=status,
            code=code,
        )

    def _validate_project_path(
        request: Request, *, openspec_names: bool = False
    ) -> JSONResponse | None:
        for field, value in request.path_params.items():
            valid = (
                is_openspec_reference_name(value)
                if openspec_names and field in {"change_name", "capability"}
                else _OPAQUE_ID.fullmatch(value) is not None
            )
            if not valid:
                return _agent_validation_problem(request, f"invalid {field}", [field])
        if request.path_params["workspace_id"] != active_workspace_id:
            return _project_problem(request, 404, "workspace_not_found", "Workspace not found")
        return None

    async def _parse_project_body[T: BaseModel](
        request: Request, model: type[T]
    ) -> T | JSONResponse:
        try:
            body = await request.json()
        except ValueError:
            return _agent_validation_problem(request, "invalid JSON body", ["body"])
        try:
            return model.model_validate(body, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {".".join(str(part) for part in error["loc"]) or "body" for error in exc.errors()}
            )
            return _agent_validation_problem(request, "invalid project request", errors)

    async def _parse_board_body[T: BaseModel](request: Request, model: type[T]) -> T | JSONResponse:
        try:
            body = await request.body()
        except Exception:
            return _agent_validation_problem(request, "invalid JSON body", ["body"])
        try:
            return model.model_validate_json(body, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {".".join(str(part) for part in error["loc"]) or "body" for error in exc.errors()}
            )
            return _agent_validation_problem(request, "invalid project request", errors)

    async def _project_payload[T: (ProjectCreate, ProjectPatch)](
        request: Request, model: type[T]
    ) -> T | JSONResponse:
        payload = await _parse_project_body(request, model)
        if isinstance(payload, JSONResponse):
            return payload
        if isinstance(payload, ProjectPatch) and "board_enabled" in payload.model_fields_set:
            if board_store is None or payload.board_enabled is None:
                return _agent_validation_problem(
                    request, "board_enabled requires board support and a boolean", ["board_enabled"]
                )
        if isinstance(payload, ProjectPatch) and "openspec_enabled" in payload.model_fields_set:
            if openspec_store is None or payload.openspec_enabled is None:
                return _agent_validation_problem(
                    request,
                    "openspec_enabled requires OpenSpec support and a boolean",
                    ["openspec_enabled"],
                )
        if "name" in payload.model_fields_set and (
            payload.name is None or not payload.name.strip()
        ):
            return _agent_validation_problem(request, "name must be nonblank text", ["name"])
        if payload.directory is not None:
            assert project_workspace_root is not None
            try:
                directory = await run_in_threadpool(
                    resolve_project_directory,
                    payload.directory,
                    project_workspace_root,
                    relative_only=True,
                )
            except ValueError as exc:
                return _agent_validation_problem(request, str(exc), ["directory"])
            payload.directory = str(directory)
        return payload

    def _project_json(project: Project) -> dict[str, Any]:
        assert project_workspace_root is not None
        exclude: set[str] = set()
        if board_store is None:
            exclude.add("board_enabled")
        if openspec_store is None:
            exclude.add("openspec_enabled")
        return project_to_dto(project, project_workspace_root).model_dump(
            mode="json", exclude=exclude or None
        )

    async def list_projects_route(request: Request) -> Response:
        sort = request.query_params.get("sort")
        if sort not in (None, "name"):
            return _agent_validation_problem(request, "Unsupported catalog sort", ["sort"])
        if (error := _validate_project_path(request)) is not None:
            return error
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            return _agent_validation_problem(request, "limit must be an integer", ["limit"])
        if not 1 <= limit <= 200:
            return _agent_validation_problem(request, "limit must be between 1 and 200", ["limit"])
        cursor = request.query_params.get("cursor")
        if cursor is not None and _OPAQUE_ID.fullmatch(cursor) is None:
            return _agent_validation_problem(request, "invalid cursor", ["cursor"])
        try:
            page = await store.list_projects_page(
                request.path_params["workspace_id"], limit, cursor, sort=sort
            )
        except CatalogCursorNotFound as exc:
            return _agent_validation_problem(request, str(exc), ["cursor"])
        return _json_response(
            request,
            {
                "items": [_project_json(project) for project in page.items],
                "next_cursor": page.cursor,
            },
        )

    async def create_project_route(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        payload = await _project_payload(request, ProjectCreate)
        if isinstance(payload, JSONResponse):
            return payload
        workspace_id = request.path_params["workspace_id"]
        try:
            project = await store.create_project(
                Project(ids.new_id(), workspace_id, payload.name, payload.directory)
            )
        except ProjectNameConflict:
            return _project_problem(request, 409, "project_name_conflict", "Project name conflict")
        return _json_response(
            request,
            _project_json(project),
            status=201,
            headers={"Location": f"/v1/workspaces/{workspace_id}/projects/{project.id}"},
        )

    async def get_project_route(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        try:
            project = await store.get_project(
                request.path_params["project_id"], workspace_id=request.path_params["workspace_id"]
            )
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        return _json_response(request, _project_json(project))

    async def update_project_route(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        payload = await _project_payload(request, ProjectPatch)
        if isinstance(payload, JSONResponse):
            return payload
        changes = payload.model_dump(exclude_unset=True)
        workspace = request.path_params["workspace_id"]
        project_id = request.path_params["project_id"]
        enabling = changes.get("openspec_enabled") is True
        root: Path | None = None
        try:
            if enabling:
                assert openspec_probe is not None
                current = await store.get_project(project_id, workspace_id=workspace)
                root = await _openspec_enable_root(current)
            project = await store.patch_project(
                workspace,
                project_id,
                lambda current: replace(current, **changes),
            )
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except ProjectNameConflict:
            return _project_problem(request, 409, "project_name_conflict", "Project name conflict")
        except OpenSpecCliUnavailable as exc:
            await _disable_openspec_after_failed_check(workspace, project_id, enabling)
            return _openspec_problem(request, exc)
        except OpenSpecVersionUnsupported as exc:
            await _disable_openspec_after_failed_check(workspace, project_id, enabling)
            return _openspec_problem(request, exc)
        except ValueError as exc:
            return _agent_validation_problem(request, str(exc), ["directory"])
        if enabling and root is not None and openspec_observer is not None:
            await openspec_observer.baseline(project.id, root)
        return _json_response(request, _project_json(project))

    async def _openspec_enable_root(project: Project) -> Path:
        assert openspec_probe is not None
        if project.directory is None:
            raise ValueError("Project directory is required to enable OpenSpec support.")
        root = Path(project.directory)
        if not await asyncio.to_thread(root.is_dir):
            raise ValueError("Project directory is not available.")
        has_root = await asyncio.to_thread(
            lambda: (root / "openspec").is_dir() and not (root / "openspec").is_symlink()
        )
        if not has_root:
            raise ValueError("Project directory does not contain an openspec directory.")
        probe = await openspec_probe.check(str(root), refresh=True)
        if not probe.available:
            raise OpenSpecCliUnavailable(probe.detail)
        if not probe.supported:
            raise OpenSpecVersionUnsupported(probe.version or "unknown", probe.supported_range)
        return root

    async def _disable_openspec_after_failed_check(
        workspace: str, project_id: str, enabling: bool
    ) -> None:
        if not enabling:
            return
        try:
            await store.patch_project(
                workspace,
                project_id,
                lambda current: replace(current, openspec_enabled=False),
            )
        except (ProjectNotFound, ProjectNameConflict):
            pass

    def _openspec_problem(request: Request, exc: OpenSpecError) -> JSONResponse:
        if isinstance(exc, OpenSpecUnavailable):
            status, code, title = 404, "openspec_unavailable", "OpenSpec unavailable"
        elif isinstance(exc, OpenSpecChangeNotFound):
            status, code, title = 404, "openspec_change_not_found", "OpenSpec change not found"
        elif isinstance(exc, OpenSpecFileNotFound):
            status, code, title = 404, "openspec_file_not_found", "OpenSpec file not found"
        elif isinstance(exc, OpenSpecSectionNotFound):
            status, code, title = 404, "openspec_section_not_found", "OpenSpec section not found"
        elif isinstance(exc, (OpenSpecArchiveAmbiguous, OpenSpecSectionAmbiguous)):
            status, code, title = (
                409,
                "openspec_reference_ambiguous",
                "Ambiguous OpenSpec reference",
            )
        elif isinstance(exc, OpenSpecCliUnavailable):
            status, code, title = 409, "openspec_cli_unavailable", "OpenSpec CLI unavailable"
        else:
            status, code, title = (
                409,
                "openspec_version_unsupported",
                "OpenSpec version unsupported",
            )
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/" + code.replace("_", "-"),
            title=title,
            status=status,
            code=code,
            detail=str(exc) or None,
            archive_candidates=exc.candidates
            if isinstance(exc, OpenSpecArchiveAmbiguous)
            else None,
            section_candidates=exc.candidates
            if isinstance(exc, OpenSpecSectionAmbiguous)
            else None,
        )

    async def _openspec_scope(request: Request) -> tuple[Project, Path, Any]:
        assert openspec_probe is not None
        project = await store.get_project(
            request.path_params["project_id"],
            workspace_id=request.path_params["workspace_id"],
        )
        root, probe = await eligible_openspec(project, openspec_probe)
        return project, root, probe

    async def resolve_openspec_reference(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        query = request.query_params
        fields = {
            "change",
            "archived",
            "artifact",
            "capability",
            "section",
            "lookup_archive",
            "created",
        }
        invalid = {
            field for field in query if field not in fields or len(query.getlist(field)) != 1
        }
        change = query.get("change", "")
        artifact = query.get("artifact")
        capability = query.get("capability")
        section = query.get("section")
        archived = query.get("archived", "false")
        lookup_archive = query.get("lookup_archive", "false")
        hint = query.get("created")
        created: date | None = None
        if not is_openspec_reference_name(change):
            invalid.add("change")
        if artifact is not None and artifact not in {"proposal", "design", "tasks", "specs"}:
            invalid.add("artifact")
        if capability is not None and (
            artifact != "specs" or not is_openspec_reference_name(capability)
        ):
            invalid.add("capability")
        if section is not None and (artifact != "tasks" or not section.strip()):
            invalid.add("section")
        if archived not in {"true", "false"}:
            invalid.add("archived")
        if lookup_archive not in {"true", "false"} or (lookup_archive == archived == "true"):
            invalid.add("lookup_archive")
        if hint is not None:
            try:
                created = date.fromisoformat(hint)
            except ValueError:
                invalid.add("created")
            else:
                if lookup_archive != "true" or created.isoformat() != hint:
                    invalid.add("created")
        if invalid:
            return _agent_validation_problem(request, "Invalid OpenSpec reference", sorted(invalid))
        try:
            project, root, _ = await _openspec_scope(request)
            resolution = await run_in_threadpool(
                OpenSpecReader(root).resolve_reference,
                change,
                archived=archived == "true",
                artifact=artifact,
                capability=capability,
                section=section,
                lookup_archive=lookup_archive == "true",
                created=created,
            )
            dto = OpenSpecReferenceResolution.model_validate(
                {"project_id": project.id, **resolution}
            )
            return _json_response(request, dto.model_dump(mode="json", exclude_unset=True))
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)

    async def get_openspec_state(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        try:
            project, root, probe = await _openspec_scope(request)
            assert active_workspace_id is not None and project_workspace_root is not None
            context = SkillContext(
                active_workspace_id,
                str(project_workspace_root),
                project.id,
                str(root),
            )
            templates = await run_in_threadpool(
                discover_command_templates,
                context,
                data_dir if data_dir is not None else Path.cwd(),
                built_in_skill_roots,
            )
            actions = action_payloads(templates, exec_enabled=exec_enabled)
            state = await run_in_threadpool(OpenSpecReader(root).state, actions)
            state["compatibility"] = {
                "supported": probe.supported,
                "version": probe.version,
                "install_scope": probe.install_scope,
                "supported_range": probe.supported_range,
            }
            dto = OpenSpecState.model_validate(state)
            return _json_response(
                request, dto.model_dump(mode="json", by_alias=True, exclude_unset=True)
            )
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)

    async def get_openspec_change(request: Request) -> Response:
        return await _openspec_detail(request, archived=False)

    async def get_openspec_archived_change(request: Request) -> Response:
        return await _openspec_detail(request, archived=True)

    async def _openspec_detail(request: Request, *, archived: bool) -> Response:
        if (error := _validate_project_path(request, openspec_names=True)) is not None:
            return error
        try:
            _, root, _ = await _openspec_scope(request)
            detail = await run_in_threadpool(
                OpenSpecReader(root).detail,
                request.path_params["change_name"],
                archived=archived,
            )
            dto = OpenSpecChangeDetail.model_validate(detail)
            return _json_response(
                request, dto.model_dump(mode="json", by_alias=True, exclude_unset=True)
            )
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)

    async def get_openspec_artifact(request: Request) -> Response:
        return await _openspec_artifact(request, archived=False)

    async def get_openspec_archived_artifact(request: Request) -> Response:
        return await _openspec_artifact(request, archived=True)

    async def _openspec_artifact(request: Request, *, archived: bool) -> Response:
        if (error := _validate_project_path(request, openspec_names=True)) is not None:
            return error
        try:
            _, root, _ = await _openspec_scope(request)
            artifact = await run_in_threadpool(
                OpenSpecReader(root).read_artifact,
                request.path_params["change_name"],
                request.path_params["artifact"],
                archived=archived,
            )
            return _json_response(request, artifact)
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)

    async def get_openspec_delta_spec(request: Request) -> Response:
        return await _openspec_delta(request, archived=False)

    async def get_openspec_archived_delta_spec(request: Request) -> Response:
        return await _openspec_delta(request, archived=True)

    async def _openspec_delta(request: Request, *, archived: bool) -> Response:
        if (error := _validate_project_path(request, openspec_names=True)) is not None:
            return error
        try:
            _, root, _ = await _openspec_scope(request)
            artifact = await run_in_threadpool(
                OpenSpecReader(root).read_delta_spec,
                request.path_params["change_name"],
                request.path_params["capability"],
                archived=archived,
            )
            return _json_response(request, artifact)
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)

    async def list_openspec_archive(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        try:
            _, root, _ = await _openspec_scope(request)
            changes = await run_in_threadpool(OpenSpecReader(root).list_archive)
            dto = OpenSpecArchive.model_validate({"changes": changes})
            return _json_response(
                request, dto.model_dump(mode="json", by_alias=True, exclude_unset=True)
            )
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)

    async def delete_project_route(request: Request) -> Response:
        if (error := _validate_project_path(request)) is not None:
            return error
        try:
            await store.delete_project(
                request.path_params["workspace_id"], request.path_params["project_id"]
            )
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except ProjectInUse:
            return _project_problem(request, 409, "project_in_use", "Project still has sessions")
        return Response(status_code=204)

    board_problems = {
        ProjectNotFound: (404, "project_not_found", "Project not found"),
        BoardUnavailable: (404, "project_board_unavailable", "Project board unavailable"),
        BoardColumnNotFound: (404, "project_board_column_not_found", "Board column not found"),
        BoardCardNotFound: (404, "project_board_card_not_found", "Board card not found"),
        BoardCreationConflict: (409, "project_board_creation_conflict", "Card creation conflict"),
        BoardMoveConflict: (409, "project_board_move_conflict", "Card action is unavailable"),
        BoardWorkerConflict: (409, "board_worker_conflict", "Worker unavailable"),
        BoardWorkRequestConflict: (409, "board_work_request_conflict", "Work request conflict"),
        BoardRunConflict: (409, "project_board_run_conflict", "Card launch conflict"),
        BoardRunSkillUnavailable: (
            409,
            "board_run_skill_unavailable",
            "Requested Skill unavailable",
        ),
        BoardResultNotFound: (404, "project_board_result_not_found", "Result unavailable"),
        BoardReviewCommentNotFound: (
            404,
            "project_board_review_comment_not_found",
            "Review comment not found",
        ),
        BoardReviewCommentConflict: (
            409,
            "project_board_review_comment_conflict",
            "Review comment decision conflict",
        ),
        BoardDebateNotFound: (
            404,
            "project_board_debate_not_found",
            "Debate run unavailable",
        ),
        BoardDebateConflict: (
            409,
            "project_board_debate_conflict",
            "Debate continuation conflict",
        ),
        BoardTaskTypeConflict: (409, "project_board_task_type_conflict", "Card type changed"),
        AgentNotFound: (404, "agent_not_found", "Agent not found"),
        AgentArchived: (409, "agent_archived", "Agent is archived"),
        RoleNotFound: (404, "role_not_found", "Role not found"),
        RoleArchived: (409, "role_archived", "Role is archived"),
    }
    board_errors = tuple(board_problems)

    def _board_route(
        operation: Callable[[Request, ProjectBoardStore, str, str], Awaitable[Response]],
        *,
        retired_workflow: bool = False,
    ) -> Callable[[Request], Awaitable[Response]]:
        @wraps(operation)
        async def endpoint(request: Request) -> Response:
            assert board_store is not None
            if (error := _validate_project_path(request)) is not None:
                return error
            workspace = request.path_params["workspace_id"]
            project = request.path_params["project_id"]
            try:
                if retired_workflow and board_work_store is not None:
                    await board_store.get_board_card(
                        workspace, project, request.path_params["card_id"]
                    )
                    replacement = "/v2/" + request.url.path.removeprefix("/v1/")
                    return _problem_response(
                        request,
                        typ="https://aodev.dev/problems/board-workflow-version-retired",
                        title="Board workflow version retired",
                        status=410,
                        code="board_workflow_version_retired",
                        detail=f"Use POST {replacement}.",
                    )
                return await operation(request, board_store, workspace, project)
            except BoardDependencyBlocked as exc:
                blocked = blocked_payload(exc)
                return _problem_response(
                    request,
                    typ="https://aodev.dev/problems/board-dependency-blocked",
                    title="Task has unfinished prerequisites",
                    status=409,
                    code=blocked["code"],
                    detail="Every direct prerequisite must be Done before starting work.",
                    blockers=tuple(blocked["blockers"]),
                )
            except BoardDependencyCycle as exc:
                cycle = cycle_payload(exc)
                return _problem_response(
                    request,
                    typ="https://aodev.dev/problems/board-dependency-cycle",
                    title="Dependency would create a cycle",
                    status=409,
                    code=cycle["code"],
                    detail="The proposed dependency closes a directed cycle.",
                    cycle=tuple(cycle["cycle"]),
                )
            except board_errors as exc:
                return _project_problem(request, *board_problems[type(exc)])

        return endpoint

    async def _visible_board_sessions(
        session_ids: set[str], viewer: Author
    ) -> dict[str, BoardSessionState]:
        assert board_state_store is not None
        states = await board_state_store.get_board_session_states(session_ids)
        return {
            session_id: state
            for session_id, state in states.items()
            if await _can_access_session(viewer, state)
        }

    def _board_session_metadata(state: BoardSessionState | None, viewer: Author) -> dict:
        if state is None:
            return {}
        metadata = {"title": state.title, "active_turn_id": state.active_turn_id}
        if user_input_supported:
            metadata["waiting_for_user"] = state.waiting_actor == viewer
        return metadata

    def _board_card_summaries(
        launches: tuple[BoardSessionLaunch, ...],
        sessions: dict[str, BoardSessionState],
        viewer: Author,
    ) -> dict:
        return {
            "session_count": len(launches),
            "recent_sessions": [
                {
                    "session_id": launch.session_id,
                    "created_at": launch.created_at,
                    "available": launch.session_id in sessions,
                    **_board_session_metadata(sessions.get(launch.session_id), viewer),
                }
                for launch in recent_board_sessions(launches, sessions, viewer)
            ],
        }

    def _task_link_base(link: TaskSessionLink, available: bool, *, complete: bool) -> dict:
        fields = {
            "available": available,
            "latest_at": link.latest_at,
            "origins": list(dict.fromkeys(event.origin for event in link.events)),
        }
        if complete:
            fields["events"] = [
                {**asdict(event), "message_id": event.message_id if available else None}
                for event in link.events
            ]
        return fields

    async def _session_task_links(
        session_ids: list[str], *, complete: bool = False
    ) -> dict[str, list[dict]]:
        assert task_link_store is not None and active_workspace_id is not None
        links = await task_link_store.read_task_session_links(session_ids=session_ids)
        states = await task_link_store.get_linked_task_states(
            active_workspace_id, list({link.card.card_id for link in links})
        )
        groups: dict[str, list[dict]] = {}
        ordered = sorted(links, key=lambda item: item.card.card_id)
        ordered.sort(key=lambda item: item.latest_at, reverse=True)
        for link in ordered:
            state = states.get(link.card.card_id)
            item = {
                **asdict(link.card),
                **_task_link_base(link, state is not None, complete=complete),
            }
            if state is not None:
                item.update(
                    title=state.card.title,
                    task_type=state.card.task_type,
                    column_id=state.card.column_id,
                    column_label=state.column_label,
                )
            groups.setdefault(link.session_id, []).append(item)
        return groups

    async def _card_session_links(
        card_ids: list[str], *, complete: bool = False
    ) -> dict[str, list[dict]]:
        assert task_link_store is not None
        links = await task_link_store.read_task_session_links(card_ids=card_ids)
        viewer = _viewer_author()
        states = await _visible_board_sessions({link.session_id for link in links}, viewer)
        groups: dict[str, list[dict]] = {}
        ordered = sorted(links, key=lambda item: item.session_id)
        ordered.sort(key=lambda item: item.latest_at, reverse=True)
        for link in ordered:
            state = states.get(link.session_id)
            metadata = _board_session_metadata(state, viewer)
            if state is not None:
                metadata.setdefault("waiting_for_user", False)
            item = {
                "session_id": link.session_id,
                **_task_link_base(link, state is not None, complete=complete),
                **metadata,
            }
            groups.setdefault(link.card.card_id, []).append(item)
        for items in groups.values():
            items.sort(
                key=lambda item: (
                    not item.get("waiting_for_user", False),
                    not bool(item.get("active_turn_id")),
                )
            )
        return groups

    def _task_link_page(request: Request, items: list[dict], key: str) -> Response:
        raw_limit = request.query_params.get("limit", "50")
        cursor = request.query_params.get("cursor")
        try:
            limit = int(raw_limit)
            if not 1 <= limit <= 200:
                raise ValueError
            start = (
                0
                if cursor is None
                else next(index + 1 for index, item in enumerate(items) if item[key] == cursor)
            )
        except (StopIteration, ValueError):
            return _agent_validation_problem(
                request, "invalid link pagination", ["limit", "cursor"]
            )
        page = items[start : start + limit]
        return _json_response(
            request,
            {
                "items": page,
                "next_cursor": page[-1][key] if start + limit < len(items) else None,
            },
        )

    async def list_session_tasks(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        groups = await _session_task_links([session_id], complete=True)
        return _task_link_page(request, groups.get(session_id, []), "card_id")

    async def list_card_sessions(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        card = await boards.get_board_card(ws, project, request.path_params["card_id"])
        groups = await _card_session_links([card.id], complete=True)
        return _task_link_page(request, groups.get(card.id, []), "session_id")

    async def resolve_board_card_owner(request: Request) -> Response:
        assert task_link_store is not None
        if (error := _validate_project_path(request)) is not None:
            return error
        try:
            address = await task_link_store.resolve_board_card_owner(
                request.path_params["workspace_id"], request.path_params["card_id"]
            )
        except (BoardCardNotFound, BoardUnavailable, ProjectNotFound):
            return _project_problem(
                request, 404, "project_board_card_not_found", "Card unavailable"
            )
        return _json_response(request, asdict(address))

    async def take_into_chat(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        track_work = board_work_store is not None
        payload = await _parse_board_body(request, TakeIntoChatInput)
        if isinstance(payload, JSONResponse):
            return payload
        recipients = tuple(item.root for item in payload.recipient_ids or ())
        if "recipient_ids" in payload.model_fields_set and (
            not recipients or len(set(recipients)) != len(recipients)
        ):
            return _agent_validation_problem(
                request, "invalid recipient selection", ["recipient_ids"]
            )
        viewer = _viewer_author()
        try:
            session = await store.get(payload.session_id)
            if not await _can_access_session(viewer, session):
                return _session_not_found_problem(request, payload.session_id)
            if session.assignment is not None:
                return _branch_problem(
                    request, SessionBranchError("delegated_session_read_only", 409)
                )
            receipt = await runner.start_task_chat(
                TaskChatRequest(
                    ws,
                    CardAddress(project, request.path_params["card_id"]),
                    payload.session_id,
                    viewer,
                    payload.request_id,
                    recipients or None,
                    track_work=track_work,
                )
            )
        except SessionNotFound:
            return _session_not_found_problem(request, payload.session_id)
        except TaskChatProjectMismatch:
            return _project_problem(
                request, 409, "task_chat_project_mismatch", "Session is outside the card's project"
            )
        except TaskChatRequestConflict:
            return _project_problem(
                request, 409, "task_chat_request_conflict", "Request identifier already used"
            )
        except (SessionConflict, SessionBusy):
            if len(session.agent_participants) > 1:
                return _project_problem(request, 409, "answers_pending", "Answers pending")
            return _project_problem(request, 409, "session_busy", "Session busy")
        except ParticipantReferenceError:
            return _command_validation_problem(request, "recipient is not a session member")
        except BoardDependencyBlocked:
            raise
        except ValueError as exc:
            return _command_validation_problem(request, str(exc))
        except KeyError as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-not-found",
                title="Backend not found",
                status=404,
                code="backend_not_found",
                detail=str(exc),
            )
        turn = receipt.turn
        response = turn_to_dto(turn).model_dump(mode="json", exclude={"source"})
        if track_work:
            if receipt.worker_id is None:
                return _project_problem(
                    request, 409, "task_chat_request_conflict", "Request identifier already used"
                )
            response = TakeIntoChatAdmissionV2.model_validate(
                {**response, "worker_id": receipt.worker_id}
            ).model_dump(mode="json", exclude_unset=True)
        return _json_response(
            request,
            response,
            status=202,
            headers={"Location": f"/v1/sessions/{turn.session_id}/turns/{turn.id}"},
        )

    async def _project_card_session_data(
        cards: list[dict], launches: dict[str, tuple[BoardSessionLaunch, ...]], project: str
    ) -> None:
        viewer = _viewer_author()
        session_ids = {launch.session_id for links in launches.values() for launch in links}
        if board_work_store is not None:
            session_ids.update(card_work_sessions(cards))
        sessions = await _visible_board_sessions(session_ids, viewer) if session_ids else {}
        for card in cards:
            if board_launch_store is not None:
                card.update(_board_card_summaries(launches.get(card["id"], ()), sessions, viewer))
            if board_work_store is not None:
                card["active_workers"] = [
                    worker_payload(worker, sessions, project) for worker in card["active_workers"]
                ]

    async def _apply_card_relations(
        boards: ProjectBoardStore, ws: str, project: str, cards: list[dict]
    ) -> None:
        if not cards or not isinstance(boards, BoardRelationStore):
            return
        graph = await boards.get_board_relation_graph(ws, project)
        origin_sessions = {
            link.origin.session_id for link in graph.relations if link.origin is not None
        }
        visible_sessions = (
            await _visible_board_sessions(origin_sessions, _viewer_author())
            if origin_sessions and board_state_store is not None
            else {}
        )
        known = {card.id for card in graph.board.cards}
        for card in cards:
            if card["id"] in known:
                card.update(
                    card_relations(
                        graph,
                        card["id"],
                        lambda origin: origin.session_id in visible_sessions,
                    )
                )

    async def _observe_admission_artifacts(ws: str, project: str) -> None:
        if board_artifact_reader is not None:
            owner = await store.get_project(project, workspace_id=ws)
            await board_artifact_reader.read(owner)

    async def _apply_board_artifacts(
        ws: str,
        project_id: str,
        *,
        cards: list[dict],
        results: list[dict],
    ) -> None:
        if not (cards or results):
            return
        previews = (
            await board_work_store.list_board_previews(
                ws, project_id, card_ids=tuple(card["id"] for card in cards)
            )
            if cards and board_work_store is not None
            else {}
        )
        resolved: dict[str, ResolvedArtifact] = {}
        if board_artifact_reader is not None:
            project = await store.get_project(project_id, workspace_id=ws)
            links = await board_artifact_reader.read(project)
            inputs: dict[str, list[dict]] = {card["id"]: [] for card in cards}
            outputs: dict[str, list[dict]] = {result["id"]: [] for result in results}
            origins = {
                item.link.origin.session_id
                for item in links
                if item.link.origin is not None
                and (
                    item.link.result_id in outputs
                    or (item.link.result_id is None and item.link.card_id in inputs)
                )
            }
            visible = await _visible_board_sessions(origins, _viewer_author()) if origins else {}

            def allows_origin(origin: TaskLinkSource) -> bool:
                state = visible.get(origin.session_id)
                return state is not None and state.project_id == project_id

            for item in links:
                link = item.link
                target = (
                    inputs.get(link.card_id)
                    if link.result_id is None
                    else outputs.get(link.result_id)
                )
                if target is not None:
                    target.append(item.payload(allows_origin))
            for card in cards:
                card["input_artifacts"] = inputs[card["id"]]
            for result in results:
                result["output_artifacts"] = outputs[result["id"]]
            resolved = {item.link.id: item for item in links}
        for card in cards:
            preview = previews.get(card["id"])
            if preview is None:
                continue
            card["recent_results"] = [
                result_preview_payload(item) for item in preview.recent_results
            ]
            if board_artifact_reader is not None:
                card["output_artifact_count"] = preview.output_artifact_count
                card["recent_output_artifacts"] = [
                    {
                        "result_id": link.result_id,
                        "artifact": resolved[link.id].payload(allows_origin),
                    }
                    for link in preview.recent_outputs
                    if link.id in resolved
                ]

    async def list_board_openspec_tasks(
        request: Request, boards: ProjectBoardStore, ws: str, project_id: str
    ) -> Response:
        assert board_artifact_reader is not None
        query = request.query_params
        change = query.get("change", "")
        archived = query.get("archived")
        fields = {"change", "archived"}
        invalid = set(query) - fields
        invalid.update(field for field in fields if len(query.getlist(field)) != 1)
        if not is_openspec_reference_name(change):
            invalid.add("change")
        if archived not in {"true", "false"}:
            invalid.add("archived")
        if invalid:
            return _agent_validation_problem(request, "Invalid OpenSpec change", sorted(invalid))

        project = await store.get_project(project_id, workspace_id=ws)
        if not project.board_enabled:
            raise BoardUnavailable("project board is disabled")
        try:
            matches = await board_artifact_reader.reverse(
                project, change, archived=archived == "true"
            )
        except OpenSpecError as exc:
            return _openspec_problem(request, exc)
        items = ProjectBoardOpenSpecTasks.model_validate({"items": matches})
        return _json_response(request, items.model_dump(mode="json"))

    async def list_board_card_results(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert board_work_store is not None
        card_id = request.path_params["card_id"]
        viewer = _viewer_author()
        binding = (ws, project, card_id, viewer.kind, viewer.id)
        cursor = request.query_params.get("cursor")
        try:
            limit = int(request.query_params.get("limit", "50"))
            before = None if cursor is None else int(board_result_cursor.decode(cursor, binding))
            page = await board_work_store.list_card_results(
                ws, project, card_id, limit=limit, before=before
            )
        except ValueError:
            return _agent_validation_problem(
                request, "invalid result pagination", ["limit", "cursor"]
            )
        items = [history_result_payload(result) for result in page.items]
        session_ids = {item["session_id"] for item in items if "session_id" in item}
        sessions = await _visible_board_sessions(session_ids, viewer) if session_ids else {}
        for item in items:
            project_worker_links(item, sessions, project)
        await _apply_board_artifacts(ws, project, cards=[], results=items)
        return _json_response(
            request,
            {
                "items": items,
                "next_cursor": None
                if page.cursor is None
                else board_result_cursor.encode(page.cursor, binding),
            },
        )

    async def get_board(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        board = await boards.get_board(ws, project)
        payload = board_payload(board, include_work=board_work_store is not None)
        launches = (
            await board_launch_store.list_board_session_launches(ws, project)
            if board_launch_store is not None
            else {}
        )
        await _project_card_session_data(payload["cards"], launches, project)
        if task_link_store is not None:
            links = await _card_session_links([card["id"] for card in payload["cards"]])
            for card in payload["cards"]:
                items = links.get(card["id"], [])
                card.update(linked_session_count=len(items), linked_sessions=items[:3])
        await _apply_card_relations(boards, ws, project, payload["cards"])
        await _apply_board_artifacts(ws, project, cards=payload["cards"], results=[])
        return _json_response(request, payload)

    async def rename_board_column(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        payload = await _parse_project_body(request, ProjectBoardColumnPatch)
        if isinstance(payload, JSONResponse):
            return payload
        if not payload.label.strip():
            return _agent_validation_problem(request, "label must be nonblank text", ["label"])
        column = await boards.rename_board_column(
            ws, project, request.path_params["column_id"], payload.label
        )
        return _json_response(request, asdict(column))

    async def create_board_card(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        payload = await _parse_board_body(request, ProjectBoardCardCreate)
        if isinstance(payload, JSONResponse):
            return payload
        if not payload.title.strip():
            return _agent_validation_problem(request, "title must be nonblank text", ["title"])
        if "task_type" in payload.model_fields_set and not board_runs_supported:
            return _agent_validation_problem(
                request, "task_type requires project-board-runs", ["task_type"]
            )
        if payload.task_type is None and "task_type" in payload.model_fields_set:
            return _agent_validation_problem(
                request, "task_type must be a supported type", ["task_type"]
            )
        task_type = (
            BoardTaskType(payload.task_type.value) if payload.task_type else BoardTaskType.TASK
        )
        if task_type not in available_board_types:
            return _agent_validation_problem(
                request, f"{task_type} task type requires scenario-runs-{task_type}", ["task_type"]
            )
        card = await boards.create_board_card(
            ws,
            project,
            creation_id=payload.creation_id,
            title=payload.title,
            description=payload.description,
            task_type=task_type,
        )
        created = board_card_payload(card)
        await _apply_card_relations(boards, ws, project, [created])
        return _json_response(
            request,
            created,
            status=201,
            headers={"Location": f"/v1/workspaces/{ws}/projects/{project}/board/cards/{card.id}"},
        )

    async def get_board_card(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        card = await boards.get_board_card(ws, project, request.path_params["card_id"])
        payload = board_card_payload(card, include_work=board_work_store is not None)
        launches = (
            await board_launch_store.list_board_session_launches(ws, project, card.id)
            if board_launch_store is not None
            else {}
        )
        await _project_card_session_data([payload], launches, project)
        if task_link_store is not None:
            items = (await _card_session_links([card.id])).get(card.id, [])
            payload.update(linked_session_count=len(items), linked_sessions=items[:3])
        await _apply_card_relations(boards, ws, project, [payload])
        await _apply_board_artifacts(ws, project, cards=[payload], results=[])
        return _json_response(request, payload)

    async def update_board_card(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        if not board_runs_supported:
            return _project_problem(
                request, 404, "project_board_unavailable", "Project board unavailable"
            )
        payload = await _parse_board_body(request, ProjectBoardCardPatch)
        if isinstance(payload, JSONResponse):
            return payload
        if payload.task_type.value == BoardTaskType.DEBATE.value and not scenario_runs_supported:
            return _agent_validation_problem(
                request, "debate task type requires scenario-runs-debate", ["task_type"]
            )
        if payload.task_type.value == BoardTaskType.REVIEW.value and not scenario_runs_supported:
            return _agent_validation_problem(
                request, "review task type requires scenario-runs-review", ["task_type"]
            )
        if payload.task_type.value == BoardTaskType.IDEAS.value and not scenario_runs_supported:
            return _agent_validation_problem(
                request, "ideas task type requires scenario-runs-ideas", ["task_type"]
            )
        card = await boards.update_board_card_task_type(
            ws,
            project,
            request.path_params["card_id"],
            BoardTaskType(payload.task_type.value),
        )
        updated = board_card_payload(card)
        await _apply_card_relations(boards, ws, project, [updated])
        return _json_response(request, updated)

    async def list_board_card_runs(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert isinstance(boards, ProjectBoardRunStore)
        history = await boards.list_board_card_runs(ws, project, request.path_params["card_id"])
        viewer = _viewer_author()
        sessions = (
            await _visible_board_sessions({item.session_id for item in history}, viewer)
            if board_launch_store is not None
            else None
        )
        return _json_response(
            request,
            {
                "items": [
                    {
                        "launch_id": item.launch_id,
                        "session_id": item.session_id,
                        "task_type": item.task_type.value,
                        "created_at": item.created_at,
                        "available": (
                            item.available if sessions is None else item.session_id in sessions
                        ),
                        **(
                            _board_session_metadata(sessions.get(item.session_id), viewer)
                            if sessions is not None
                            else {}
                        ),
                        **(
                            {"scenario_status": item.scenario_status}
                            if item.scenario_status is not None
                            else {}
                        ),
                        **({"result_id": item.result_id} if item.result_id is not None else {}),
                        **(asdict(item.requested_skill) if item.requested_skill else {}),
                    }
                    for item in history
                ]
            },
        )

    async def list_board_run_skills(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert board_run_skill_store is boards
        assert isinstance(boards, SqliteSessionStore)
        agent_ids = request.query_params.getlist("agent_id")
        role_ids = tuple(request.query_params.getlist("session_role_ids"))
        if len(agent_ids) != 1 or _OPAQUE_ID.fullmatch(agent_ids[0]) is None:
            return _agent_validation_problem(
                request, "one valid agent_id is required", ["agent_id"]
            )
        if any(_OPAQUE_ID.fullmatch(role) is None for role in role_ids):
            return _agent_validation_problem(
                request, "invalid session role IDs", ["session_role_ids"]
            )
        if role_ids and (role_api is None or not role_api.ready):
            return _agent_validation_problem(
                request, "session role selection requires session-roles", ["session_role_ids"]
            )
        agent, role_ids = await boards.get_board_run_member(ws, project, agent_ids[0], role_ids)
        choices = await runner.board_run_skill_choices(project, agent, role_ids)
        payload = ProjectBoardRunSkills.model_validate(
            {
                "items": [
                    {
                        "skill_ref": reference,
                        "name": skill.name,
                        "description": skill.description,
                        "origin": origin,
                    }
                    for reference, (skill, origin, _) in choices.items()
                ]
            }
        )
        return _json_response(request, payload.model_dump(mode="json"))

    async def create_board_run(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        if not board_runs_supported:
            return _project_problem(
                request, 404, "project_board_unavailable", "Project board unavailable"
            )
        work_actor = _viewer_author() if board_work_store is not None else None
        model = ProjectBoardCardRunCreateV2 if work_actor is not None else ProjectBoardCardRunCreate
        payload = await _parse_board_body(request, model)
        if isinstance(payload, JSONResponse):
            return payload
        body = payload.root
        single = isinstance(body, (ProjectBoardCardRunCreate1, ProjectBoardCardRunCreateV21))
        skill_ref = getattr(body, "skill_ref", None)
        if "skill_ref" in body.model_fields_set:
            if (
                board_run_skill_store is None
                or not single
                or body.task_type.value not in ("task", "bug", "feature", "improvement")
                or skill_ref is None
            ):
                return _agent_validation_problem(
                    request, "skill_ref requires an ordinary single-agent v2 run", ["skill_ref"]
                )
            try:
                if SkillRef.parse(skill_ref).legacy:
                    raise ValueError("legacy reference")
            except ValueError:
                return _agent_validation_problem(
                    request,
                    "skill_ref must be a canonical qualified Skill reference",
                    ["skill_ref"],
                )
        is_debate = body.task_type.value == BoardTaskType.DEBATE.value
        is_review = body.task_type.value == BoardTaskType.REVIEW.value
        if is_debate and not scenario_runs_supported:
            return _agent_validation_problem(
                request, "Debate launch requires scenario-runs-debate", ["task_type"]
            )
        if is_review and not scenario_runs_supported:
            return _agent_validation_problem(
                request, "Review launch requires scenario-runs-review", ["task_type"]
            )
        if (
            body.task_type.value == BoardTaskType.IDEAS.value
            or body.max_proposals is not None
            or body.input_result_id is not None
        ) and not scenario_runs_supported:
            return _agent_validation_problem(
                request,
                "scenario launch fields require scenario-runs-ideas",
                ["task_type", "input_result_id"],
            )
        review_settings = sorted(body.model_fields_set & {"holder_index"})
        if review_settings and not is_review:
            return _agent_validation_problem(
                request,
                "holder index is only valid for Review launches",
                review_settings,
            )
        if "max_rounds" in body.model_fields_set and not (is_review or is_debate):
            return _agent_validation_problem(
                request,
                "round limit is only valid for Review and Debate launches",
                ["max_rounds"],
            )
        if (is_review or is_debate) and "max_rounds" in body.model_fields_set:
            if body.max_rounds is None:
                return _agent_validation_problem(
                    request, "max_rounds must be an integer from one to ten", ["max_rounds"]
                )
        if (is_review or is_debate) and "max_proposals" in body.model_fields_set:
            return _agent_validation_problem(
                request,
                "proposal limit is only valid for Ideas launches",
                ["max_proposals"],
            )
        if is_review:
            if single:
                return _agent_validation_problem(
                    request,
                    "Review requires two to four agent participants",
                    ["agent_participants"],
                )
            if "holder_index" not in body.model_fields_set or body.holder_index is None:
                return _agent_validation_problem(
                    request, "Review requires holder_index", ["holder_index"]
                )
        if is_debate and single:
            return _agent_validation_problem(
                request,
                "Debate requires two to four agent participants",
                ["agent_participants"],
            )
        if single:
            role_ids = tuple(dict.fromkeys(item.root for item in (body.session_role_ids or ())))
            if role_ids and (role_api is None or not role_api.ready):
                return _agent_validation_problem(
                    request, "session role selection requires session-roles", ["session_role_ids"]
                )
            agent = await store.get_agent(body.agent_id)
            members = (SessionAgentMemberConfig(body.agent_id, agent.name, role_ids),)
        else:
            if body.agent_id is not None or body.session_role_ids is not None:
                return _agent_validation_problem(
                    request,
                    "group launch uses only agent_participants",
                    ["agent_id", "session_role_ids"],
                )
            members = tuple(
                SessionAgentMemberConfig(
                    member.agent_id,
                    member.display_name,
                    tuple(item.root for item in (member.session_role_ids or ())),
                )
                for member in body.agent_participants
            )
            if any(member.role_ids for member in members) and (
                role_api is None or not role_api.ready
            ):
                return _agent_validation_problem(
                    request,
                    "participant role selection requires session-roles",
                    ["agent_participants.session_role_ids"],
                )
            if len(members) > 1 and any(
                not mention_name_is_valid(member.display_name) for member in members
            ):
                return _agent_validation_problem(
                    request,
                    "participant display names must use valid group names",
                    ["agent_participants.display_name"],
                )
        try:
            description = None
            if work_actor is None:
                card = await boards.get_board_card(ws, project, request.path_params["card_id"])
                description = card.description or ""
            launch = BoardRunLaunch(
                body.launch_id,
                BoardTaskType(body.task_type.value),
                description,
                members,
                body.max_proposals,
                body.input_result_id,
                holder_index=body.holder_index,
                max_rounds=body.max_rounds,
                work_actor=work_actor,
                skill_ref=skill_ref,
            )
            assert isinstance(boards, ProjectBoardRunStore)
            await _observe_admission_artifacts(ws, project)
            if skill_ref is None:
                admission = await boards.create_board_run(
                    ws, project, request.path_params["card_id"], launch
                )
            else:

                async def resolve_skill(
                    agent: AgentConfig, roles: tuple[str, ...]
                ) -> tuple[BoardRequestedSkill, str | None] | None:
                    choices = await runner.board_run_skill_choices(project, agent, roles)
                    if (choice := choices.get(skill_ref)) is None:
                        return None
                    skill, _, ambiguous_id = choice
                    return BoardRequestedSkill(skill_ref, skill.name), ambiguous_id

                admission = await boards.create_board_run(
                    ws, project, request.path_params["card_id"], launch, resolve_skill=resolve_skill
                )
        except BoardDependencyBlocked:
            raise
        except ValueError as exc:
            return _agent_validation_problem(request, str(exc), ["agent_participants"])
        if not admission.replayed and admission.turn is not None:
            await runner.activate_board_run(
                admission.turn,
                max_proposals=launch.max_proposals,
                attachment=admission.input_result_document,
            )
        response = {
            "launch_id": admission.launch_id,
            "session_id": admission.session_id,
            "task_type": admission.task_type.value,
            "turn_id": admission.turn_id,
        }
        if admission.requested_skill is not None:
            response.update(asdict(admission.requested_skill))
        if work_actor is not None:
            response = ProjectBoardCardRunV2.model_validate(
                {**response, "worker_id": admission.worker_id}
            ).model_dump(mode="json", exclude_unset=True)
        return _json_response(
            request,
            response,
            status=201,
            headers={"Location": f"/v1/sessions/{admission.session_id}"},
        )

    async def close_board_review_comment(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert isinstance(boards, ProjectBoardReviewStore)
        actor = _viewer_author()
        thread = await boards.close_board_review_comment(
            ws,
            project,
            request.path_params["card_id"],
            request.path_params["launch_id"],
            request.path_params["comment_id"],
            actor,
            "User",
        )
        dto = ReviewThreadDto.model_validate(thread.to_dict())
        return _json_response(request, dto.model_dump(mode="json", exclude_none=True))

    def _debate_invalid_problem(request: Request, errors: list[str] | None = None) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/project-board-debate-invalid",
            title="Invalid Debate continuation",
            status=422,
            code="project_board_debate_invalid",
            detail="The Debate continuation contains malformed or inapplicable edits.",
            errors=errors,
        )

    async def continue_board_debate(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert isinstance(boards, ProjectBoardDebateStore)
        actor = _viewer_author()
        if actor.kind != "human":
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/project-board-debate-human-required",
                title="Human required",
                status=403,
                code="project_board_debate_human_required",
                detail="A human credential is required to continue a Debate.",
            )
        try:
            raw = await request.body()
        except Exception:
            return _debate_invalid_problem(request, ["body"])
        try:
            payload = DebateContinue.model_validate_json(raw, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {".".join(str(part) for part in error["loc"]) or "body" for error in exc.errors()}
            )
            return _debate_invalid_problem(request, errors)
        try:
            continuation_request = DebateContinuation(
                payload.round,
                tuple((item.idea_id, item.reason) for item in payload.closures),
                tuple(item.root for item in payload.constraints),
                tuple(item.root for item in payload.questions),
            )
        except ScenarioValidationError as exc:
            return _debate_invalid_problem(request, [str(exc)])
        try:
            continuation = await boards.continue_board_debate(
                ws,
                project,
                request.path_params["card_id"],
                request.path_params["launch_id"],
                continuation_request,
                actor,
                "User",
            )
        except ScenarioValidationError as exc:
            return _debate_invalid_problem(request, [str(exc)])
        if not continuation.replayed:
            turn = await runner.active_turn_for_session(continuation.session_id)
            if turn is not None:
                await runner.activate_board_run(turn)
        return _json_response(
            request,
            scenario_progress_to_dto(continuation.progress).model_dump(
                mode="json", exclude_unset=True
            ),
        )

    async def list_board_results(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert isinstance(boards, SqliteSessionStore)
        return _json_response(request, {"items": await boards.list_board_results(ws, project)})

    async def get_board_result(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert isinstance(boards, SqliteSessionStore)
        return _json_response(
            request, await boards.get_board_result(ws, project, request.path_params["result_id"])
        )

    async def take_board_card(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        card = await boards.take_board_card(
            ws, project, request.path_params["card_id"], _viewer_author()
        )
        payload = board_card_payload(card)
        await _apply_card_relations(boards, ws, project, [payload])
        return _json_response(request, payload)

    async def finish_board_card(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        card = await boards.finish_board_card(ws, project, request.path_params["card_id"])
        payload = board_card_payload(card)
        await _apply_card_relations(boards, ws, project, [payload])
        return _json_response(request, payload)

    async def start_board_work(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert board_work_store is not None
        body = await _parse_board_body(request, ProjectBoardTakeInput)
        if isinstance(body, JSONResponse):
            return body
        await _observe_admission_artifacts(ws, project)
        receipt = await board_work_store.start_board_work(
            ws, project, request.path_params["card_id"], _viewer_author(), body.request_id
        )
        card = board_card_payload(receipt.card, include_work=True)
        card["active_workers"] = [worker_payload(worker) for worker in card["active_workers"]]
        await _apply_card_relations(boards, ws, project, [card])
        return _json_response(
            request, {"card": card, "worker": worker_payload(asdict(receipt.work.worker))}
        )

    async def finish_board_work(
        request: Request, boards: ProjectBoardStore, ws: str, project: str
    ) -> Response:
        assert board_work_store is not None
        body = await _parse_board_body(request, ProjectBoardFinishInput)
        if isinstance(body, JSONResponse):
            return body
        receipt = await board_work_store.finish_board_work(
            ws,
            project,
            request.path_params["card_id"],
            body.worker_id,
            _viewer_author(),
            body.request_id,
            body.summary,
        )
        card = board_card_payload(receipt.card, include_work=True)
        card["active_workers"] = [worker_payload(worker) for worker in card["active_workers"]]
        await _apply_card_relations(boards, ws, project, [card])
        result = history_result_payload(receipt.result)
        if board_artifact_reader is not None:
            result["output_artifacts"] = []
        return _json_response(request, {"card": card, "result": result})

    async def create_session(request: Request) -> Response:
        try:
            body = await request.json()
        except Exception:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/validation-error",
                title="Validation error",
                status=400,
                code="validation_error",
                detail="invalid JSON body",
            )
        if isinstance(body, dict) and "project_id" in body:
            if not projects_supported:
                return _agent_validation_problem(
                    request,
                    "session project selection requires the projects capability",
                    ["project_id"],
                )
            supplied_project = body["project_id"]
            if supplied_project is not None and (
                not isinstance(supplied_project, str) or not _OPAQUE_ID.fullmatch(supplied_project)
            ):
                return _agent_validation_problem(request, "invalid project_id", ["project_id"])
        if isinstance(body, dict) and body.get("session_role_ids", []) is None:
            return _agent_validation_problem(
                request, "session_role_ids must be an array", ["session_role_ids"]
            )
        try:
            parsed = session_create_models.SessionCreate.model_validate(body, strict=True)
        except ValidationError as exc:
            errors = sorted(
                {
                    ".".join(str(part) for part in error["loc"] if part not in ("body", "root"))
                    or "body"
                    for error in exc.errors()
                }
            )
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/validation-error",
                title="Validation error",
                status=400,
                code="validation_error",
                detail="invalid session creation request",
                errors=errors,
            )
        root = parsed.root
        project_id = root.project_id
        role_ids = tuple(item.root for item in (getattr(root, "session_role_ids", None) or ()))
        if role_ids and (role_api is None or not role_api.ready):
            return _agent_validation_problem(
                request,
                "session role selection requires the session-roles capability",
                ["session_role_ids"],
            )
        try:
            if isinstance(root, session_create_models.SessionCreateByAgent):
                if not agents_supported:
                    return _problem_response(
                        request,
                        typ="https://aodev.dev/problems/validation-error",
                        title="Validation error",
                        status=400,
                        code="validation_error",
                        detail="creation by agent reference requires the agents capability",
                        errors=["agent_id"],
                    )
                session = await store.create_for_agent(
                    root.agent_id,
                    title=root.title,
                    backend_models=backend_bindings,
                    workspace_id=active_workspace_id,
                    project_id=project_id,
                    role_ids=role_ids,
                )
            elif isinstance(root, session_create_models.SessionCreateGroup):
                if not agents_supported:
                    return _problem_response(
                        request,
                        typ="https://aodev.dev/problems/validation-error",
                        title="Validation error",
                        status=400,
                        code="validation_error",
                        detail="group creation requires the agents capability",
                        errors=["agent_participants"],
                    )
                if any(member.session_role_ids for member in root.agent_participants) and (
                    role_api is None or not role_api.ready
                ):
                    return _agent_validation_problem(
                        request,
                        "participant role selection requires the session-roles capability",
                        ["agent_participants.session_role_ids"],
                    )
                normalized_names = [
                    member.display_name.strip().casefold() for member in root.agent_participants
                ]
                if any(not name or len(name) > 64 for name in normalized_names) or len(
                    set(normalized_names)
                ) != len(normalized_names):
                    return _agent_validation_problem(
                        request,
                        "participant display names must be nonempty and unique",
                        ["agent_participants.display_name"],
                    )
                if len(root.agent_participants) > 1 and any(
                    not mention_name_is_valid(member.display_name.strip())
                    for member in root.agent_participants
                ):
                    return _agent_validation_problem(
                        request,
                        "group mentions require at least two eligible participant names",
                        ["agent_participants.display_name"],
                    )
                members = tuple(
                    SessionAgentMemberConfig(
                        agent_id=member.agent_id,
                        display_name=member.display_name,
                        role_ids=tuple(item.root for item in (member.session_role_ids or ())),
                    )
                    for member in root.agent_participants
                )
                session = await store.create_group_for_agents(
                    members,
                    title=root.title,
                    workspace_id=active_workspace_id,
                    project_id=project_id,
                )
            else:
                # Read the deprecated inline fields from the raw body rather than
                # the DTO so accessing them does not emit deprecation warnings.
                for field in ("system_prompt", "max_steps"):
                    if field in body and body[field] is None:
                        return _agent_validation_problem(
                            request, f"{field} must not be null", [field]
                        )
                backend_id = body["backend_id"]
                system_prompt = body.get("system_prompt", "")
                max_steps = body.get("max_steps", 100)
                model = body.get("model")
                if model is not None:
                    binding = backend_bindings.get(backend_id)
                    if binding is None or model != binding:
                        return _agent_validation_problem(
                            request,
                            "model does not match the backend's configured binding",
                            ["model"],
                        )
                agent = inline_agent_config(
                    backend_id,
                    system_prompt=system_prompt,
                    max_steps=max_steps,
                    backend_models=backend_bindings,
                )
                session = await store.create(
                    agent,
                    title=root.title,
                    workspace_id=active_workspace_id,
                    project_id=project_id,
                    role_ids=role_ids,
                )
        except (ProjectNotFound, ProjectWorkspaceMismatch):
            return _project_problem(request, 404, "project_not_found", "Project not found")
        except RoleNotFound as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/role-not-found",
                title="Role not found",
                status=404,
                code="role_not_found",
                detail=str(exc),
            )
        except RoleArchived as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/role-archived",
                title="Role archived",
                status=409,
                code="role_archived",
                detail=str(exc),
            )
        except AgentNotFound as exc:
            return _agent_not_found_problem(request, exc.agent_id)
        except AgentArchived as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/agent-archived",
                title="Agent archived",
                status=409,
                code="agent_archived",
                detail=f"Agent {exc.agent_id!r} is archived.",
            )
        payload = await _session_detail(session)
        headers = {"location": f"/v1/sessions/{session.id}"}
        return _json_response(request, payload, status=201, headers=headers)

    async def list_sessions(request: Request) -> Response:
        project_id = request.query_params.get("project_id")
        project_filter: dict[str, str] = {}
        if project_id is not None:
            if not projects_supported:
                return _agent_validation_problem(
                    request,
                    "session project filtering requires the projects capability",
                    ["project_id"],
                )
            if not _OPAQUE_ID.fullmatch(project_id):
                return _agent_validation_problem(request, "invalid project_id", ["project_id"])
            try:
                await store.get_project(project_id, workspace_id=active_workspace_id)
            except ProjectNotFound:
                return _project_problem(request, 404, "project_not_found", "Project not found")
            project_filter["project_id"] = project_id
        limit = min(int(request.query_params.get("limit", 50)), 200)
        agent_id = request.query_params.get("agent_id")
        cursor = request.query_params.get("cursor")
        page = await store.list(limit=limit, cursor=cursor, agent_id=agent_id, **project_filter)
        roles = (
            await role_index(
                store, [role_id for summary in page.items for role_id in summary.role_ids]
            )
            if role_api is not None
            else {}
        )
        items = []
        linked = (
            await _session_task_links([summary.id for summary in page.items])
            if task_link_store is not None
            else {}
        )
        for summary in page.items:
            session = await store.get(summary.id)
            items.append(await _session_detail(session, roles, linked.get(session.id, [])))
        return _json_response(request, {"items": items, "next_cursor": page.cursor})

    async def get_session(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        return _json_response(request, await _session_detail(session))

    async def _session_detail(
        session: Session, roles: dict | None = None, task_links: list[dict] | None = None
    ) -> dict:
        if (
            role_api is not None
            and session.agent is not None
            and session.agent.role_settings is not None
        ):
            session = replace(
                session, agent=await capture_turn_role_settings(session.agent, role_api.catalog)
            )
        session_role_ids = session.selected_role_ids
        summary = SessionSummary(
            id=session.id,
            agent_id=session.agent.id if session.agent else "",
            title=session.title,
            created_at=session.created_at or "",
            updated_at=session.updated_at or "",
            message_count=len(session.messages),
            role_ids=session_role_ids,
        )
        active = await runner.active_turn_for_session(session.id)
        role_fields: dict = {}
        if role_api is not None:
            roles = roles if roles is not None else await role_index(store, session_role_ids)
            agent_role = (
                session.agent.role_settings.role_id
                if session.agent is not None and session.agent.role_settings is not None
                else None
            )
            role_fields = {
                "agent_role_ids": (agent_role,) if agent_role is not None else (),
                "session_role_ids": session_role_ids,
                "unavailable_session_role_ids": tuple(
                    role_id
                    for role_id in session_role_ids
                    if role_id not in roles or roles[role_id].archived
                ),
            }
        detail = session_to_json(
            session,
            summary,
            active_turn_id=active.id if active else None,
            include_project_id=projects_supported,
            include_panel=session_panel_supported,
            waiting_for_user=await _waiting_for_user(session.id),
            **role_fields,
        )
        if branch_store is not None and session.assignment is None:
            detail["branch_boundary"] = await branch_store.branch_boundary(session.id)
        if task_link_store is not None:
            if task_links is None:
                task_links = (await _session_task_links([session.id])).get(session.id, [])
            detail.update(task_link_count=len(task_links), linked_tasks=task_links[:3])
        return detail

    async def _reject_worker_input(request: Request) -> JSONResponse | None:
        if branch_store is None:
            return None
        session_id = request.path_params["session_id"]
        if await branch_store.assignment_for_session(session_id) is None:
            return None
        return _branch_problem(request, SessionBranchError("delegated_session_read_only", 409))

    async def stop_delegated_assignment(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if session.assignment is None or not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        outcome = await runner.stop_assignment(session_id)
        if outcome is None:
            return _session_not_found_problem(request, session_id)
        return _json_response(
            request, {key: value for key, value in asdict(outcome).items() if value is not None}
        )

    async def branch_session(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        assert branch_store is not None
        session_id = request.path_params["session_id"]
        try:
            payload = await request.json()
            SessionBranchInput.model_validate(payload, strict=True)
            if payload["kind"] == "text" and not payload["text"].strip():
                raise ValueError("text must not be blank")
        except (ValueError, TypeError):
            return _user_input_validation_problem(request, "invalid branch input")
        try:
            turn = await branch_store.admit_branch(
                session_id,
                _viewer_author(),
                payload,
                workspace_id=active_workspace_id,
                backend_ids=runner.branch_backend_ids,
            )
        except (SessionNotFound, ProjectNotFound):
            return _session_not_found_problem(request, session_id)
        except SessionBranchError as exc:
            return _branch_problem(request, exc)
        except ValueError as exc:
            return _user_input_validation_problem(request, str(exc))
        await runner.activate_branch(turn)
        session = await branch_store.get(turn.session_id)
        return _json_response(
            request,
            {
                "session": await _session_detail(session),
                "turn": turn_to_dto(turn).model_dump(mode="json", exclude_none=True),
            },
            status=202,
        )

    def _branch_problem(request: Request, exc: SessionBranchError) -> JSONResponse:
        title = exc.code.replace("_", " ").capitalize()
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/" + exc.code.replace("_", "-"),
            title=title,
            status=exc.status,
            code=exc.code,
            blocking_session_ids=exc.blocking_session_ids,
        )

    async def update_session(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        session_id = request.path_params["session_id"]
        try:
            body = await request.json()
        except Exception:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/validation-error",
                title="Validation error",
                status=400,
                code="validation_error",
                detail="invalid JSON body",
            )
        if not isinstance(body, dict):
            return _agent_validation_problem(request, "invalid session update", ["body"])
        if "project_id" in body and not session_project_move_supported:
            return _agent_validation_problem(
                request, "project membership is immutable", ["project_id"]
            )
        allowed = {"title", "panel", "project_id"}
        unknown = sorted(set(body) - allowed)
        if unknown:
            return _agent_validation_problem(request, "unknown session update fields", unknown)
        if "title" in body and body["title"] is not None and not isinstance(body["title"], str):
            return _agent_validation_problem(request, "title must be a string or null", ["title"])
        if "project_id" in body:
            project_id = body["project_id"]
            if project_id is not None and (
                not isinstance(project_id, str) or _OPAQUE_ID.fullmatch(project_id) is None
            ):
                return _agent_validation_problem(request, "invalid project_id", ["project_id"])
        panel = None
        if "panel" in body:
            if not session_panel_supported:
                return _agent_validation_problem(
                    request,
                    "session panel updates require the session-panel capability",
                    ["panel"],
                )
            try:
                panel = session_models.Panel.model_validate(body["panel"], strict=True)
            except ValidationError:
                return _agent_validation_problem(request, "invalid session panel", ["panel"])
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        if session_project_move_supported and session.project_id is not None:
            try:
                await store.get_project(session.project_id, workspace_id=active_workspace_id)
            except ProjectNotFound:
                return _session_not_found_problem(request, session_id)

        project_id = body.get("project_id")
        project_changed = "project_id" in body and project_id != session.project_id
        if project_changed and project_id is not None:
            try:
                await store.get_project(project_id, workspace_id=active_workspace_id)
            except ProjectNotFound:
                return _project_problem(request, 404, "project_not_found", "Project not found")
        if project_changed:
            active = await runner.active_turn_for_session(session_id)
            if active is not None:
                return _problem_response(
                    request,
                    typ="https://aodev.dev/problems/session-busy",
                    title="Session busy",
                    status=409,
                    code="session_busy",
                    detail=f"A turn ({active.id}) is already running on this session.",
                    errors=["project_id"],
                )
        try:
            await store.update_session(
                session_id,
                title=(body["title"] or "") if "title" in body else None,
                project_id=project_id,
                update_project="project_id" in body,
                workspace_id=active_workspace_id,
                panel=(SessionPanel(panel.open, panel.tab) if panel is not None else None),
            )
        except SessionBusy as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-busy",
                title="Session busy",
                status=409,
                code="session_busy",
                detail=(
                    f"A turn ({exc.active_turn_id}) is already running on this session."
                    if exc.active_turn_id is not None
                    else "The session is busy with another operation."
                ),
                errors=["project_id"],
            )
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        except ProjectNotFound:
            return _project_problem(request, 404, "project_not_found", "Project not found")
        session = await store.get(session_id)
        return _json_response(request, await _session_detail(session))

    async def delete_session(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        active = await runner.active_turn_for_session(session_id)
        if active is not None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-busy",
                title="Session busy",
                status=409,
                code="session_busy",
                detail=f"A turn ({active.id}) is already running on this session.",
                errors=["turn_id"],
            )
        deleted_sessions = (session_id,)
        try:
            confirmation = request.query_params.get("confirmation")
            if branch_store is None:
                await store.delete(session_id)
            else:
                deleted_sessions = await branch_store.delete(
                    session_id,
                    confirmation=confirmation,
                    workspace_id=active_workspace_id,
                    protect_busy=True,
                )
        except SessionBranchError as exc:
            return _branch_problem(request, exc)
        except (SessionNotFound, ProjectNotFound):
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-not-found",
                title="Session not found",
                status=404,
                code="session_not_found",
                detail=f"No session exists with id {session_id!r}.",
            )
        if mcp_service is not None:
            for deleted_session_id in deleted_sessions:
                await mcp_service.runtime.close_session(deleted_session_id)
        return Response(status_code=204, headers={"x-request-id": _request_id(request)})

    async def preview_session_deletion(request: Request) -> Response:
        assert branch_store is not None
        session_id = request.path_params["session_id"]
        try:
            count, confirmation = await branch_store.preview_deletion(
                session_id, active_workspace_id
            )
        except (SessionNotFound, ProjectNotFound):
            return _session_not_found_problem(request, session_id)
        except SessionBranchError as exc:
            return _branch_problem(request, exc)
        return _json_response(request, {"session_count": count, "confirmation": confirmation})

    # -- session commands -------------------------------------------------

    def _command_receipt(accepted) -> dict[str, Any]:
        info = accepted.command
        if accepted.turn is not None:
            return {
                "invocation_id": accepted.invocation_id,
                "name": info.name,
                "kind": "template",
                "source": info.origin,
                "turn": turn_to_dto(accepted.turn).model_dump(mode="json", exclude_none=True),
            }
        return {
            "invocation_id": accepted.invocation_id,
            "name": info.name,
            "kind": "system",
            "source": "system",
        }

    def _session_command_not_found(request: Request, name: str) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/command-not-found",
            title="Command not found",
            status=404,
            code="command_not_found",
            detail=(
                f"No callable command {name!r} is available in this session. "
                "List the session command catalog to discover available commands."
            ),
        )

    def _command_validation_problem(request: Request, detail: str) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/validation-error",
            title="Validation error",
            status=400,
            code="validation_error",
            detail=detail,
        )

    async def _session_command_busy(
        request: Request, session_id: str, error: SessionBusy | SessionConflict
    ) -> JSONResponse:
        if isinstance(error, SessionBusy):
            turn_id = error.active_turn_id
        else:
            active = await runner.active_turn_for_session(session_id)
            turn_id = active.id if active else None
        try:
            session = await store.get(session_id)
            answers_pending = len(session.agent_participants) > 1
        except SessionNotFound:
            answers_pending = False
        return _problem_response(
            request,
            typ=(
                "https://aodev.dev/problems/answers-pending"
                if answers_pending
                else "https://aodev.dev/problems/session-busy"
            ),
            title="Answers pending" if answers_pending else "Session busy",
            status=409,
            code="answers_pending" if answers_pending else "session_busy",
            detail=(
                f"A turn ({turn_id}) is already running on this session."
                if turn_id
                else "The session is busy with another operation."
            ),
            errors=["turn_id"],
            active_turn_id=turn_id,
        )

    async def list_session_commands(request: Request) -> Response:
        assert commands is not None
        session_id = request.path_params["session_id"]
        if _OPAQUE_ID.fullmatch(session_id) is None:
            return _agent_validation_problem(request, "invalid session ID", ["session_id"])
        try:
            limit = int(request.query_params.get("limit", "50"))
            if not 1 <= limit <= 200:
                raise ValueError
        except ValueError:
            return _command_validation_problem(request, "invalid limit")
        cursor = request.query_params.get("cursor")
        try:
            start = int(cursor) if cursor is not None else 0
            if start < 0:
                raise ValueError
        except ValueError:
            return _command_validation_problem(request, "invalid cursor")
        try:
            catalog = await commands.catalog(session_id, _viewer_author())
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        page = catalog[start : start + limit]
        next_cursor = str(start + len(page)) if start + len(page) < len(catalog) else None
        items = [
            {
                "name": entry.name,
                "description": entry.description,
                "kind": entry.kind,
                "argument_hint": entry.argument_hint,
                "source": entry.origin,
            }
            for entry in page
        ]
        return _json_response(request, {"items": items, "next_cursor": next_cursor})

    async def invoke_session_command(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        assert commands is not None
        session_id = request.path_params["session_id"]
        if _OPAQUE_ID.fullmatch(session_id) is None:
            return _agent_validation_problem(request, "invalid session ID", ["session_id"])
        try:
            body = await request.json()
        except Exception:
            return _command_validation_problem(request, "invalid JSON body")
        valid = isinstance(body, dict) and set(body) <= {"name", "arguments"}
        name = body.get("name") if isinstance(body, dict) else None
        arguments = body.get("arguments", "") if isinstance(body, dict) else ""
        valid = valid and isinstance(name, str) and isinstance(arguments, str)
        if valid and not re.fullmatch(r"[^/\s]\S*", name):
            valid = False
        if not valid:
            return _command_validation_problem(request, "invalid command input")
        actor = _viewer_author()
        try:
            accepted = await commands.admit(session_id, actor, CommandInput(name, arguments))
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        except UnknownCommand:
            return _session_command_not_found(request, name)
        except (SessionBusy, SessionConflict) as exc:
            return await _session_command_busy(request, session_id, exc)
        except ValueError as exc:
            return _command_validation_problem(request, str(exc))
        receipt = _command_receipt(accepted)
        headers = {}
        if accepted.turn is not None:
            headers["location"] = f"/v1/sessions/{session_id}/turns/{accepted.turn.id}"
        return _json_response(request, receipt, status=202, headers=headers)

    async def list_session_command_invocations(request: Request) -> Response:
        assert commands is not None
        session_id = request.path_params["session_id"]
        if _OPAQUE_ID.fullmatch(session_id) is None:
            return _agent_validation_problem(request, "invalid session ID", ["session_id"])
        try:
            limit = int(request.query_params.get("limit", "50"))
            if not 1 <= limit <= 200:
                raise ValueError
        except ValueError:
            return _command_validation_problem(request, "invalid limit")
        cursor = request.query_params.get("cursor")
        try:
            start = int(cursor) if cursor is not None else 0
            if start < 0:
                raise ValueError
        except ValueError:
            return _command_validation_problem(request, "invalid cursor")
        actor = _viewer_author()
        try:
            page = await commands.invocations(session_id, actor, limit=limit, cursor=cursor)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        items = []
        for invocation in page.items:
            if invocation.source == "system":
                item: dict[str, Any] = {
                    "session_id": invocation.session_id,
                    "created_at": invocation.created_at,
                    "invocation_id": invocation.id,
                    "name": invocation.name,
                    "kind": "system",
                    "source": "system",
                    "status": invocation.status or "running",
                }
                if invocation.result is not None:
                    item["result"] = {
                        "code": invocation.result.code,
                        "detail": invocation.result.detail,
                    }
                    if invocation.result.data:
                        item["result"]["data"] = dict(invocation.result.data)
            else:
                item = {
                    "session_id": invocation.session_id,
                    "created_at": invocation.created_at,
                    "invocation_id": invocation.id,
                    "name": invocation.name,
                    "kind": "template",
                    "source": invocation.source,
                    "turn_id": invocation.turn_id,
                    "user_message_id": invocation.user_message_id,
                }
            items.append(
                command_invocation_models.CommandInvocation.model_validate(item).model_dump(
                    mode="json"
                )
            )
        return _json_response(request, {"items": items, "next_cursor": page.cursor})

    async def submit_session_input(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        assert commands is not None
        session_id = request.path_params["session_id"]
        if _OPAQUE_ID.fullmatch(session_id) is None:
            return _agent_validation_problem(request, "invalid session ID", ["session_id"])
        try:
            body = await request.json()
        except Exception:
            return _command_validation_problem(request, "invalid JSON body")
        valid = isinstance(body, dict) and set(body) <= {
            "text",
            "content",
            "overrides",
            "recipient_ids",
            "group_mentions",
        }
        text = body.get("text") if isinstance(body, dict) else None
        content = body.get("content") if isinstance(body, dict) else None
        overrides = body.get("overrides", {}) if isinstance(body, dict) else {}
        recipient_ids = body.get("recipient_ids") if isinstance(body, dict) else None
        group_mentions = body.get("group_mentions", False) if isinstance(body, dict) else False
        valid = valid and type(group_mentions) is bool
        valid = valid and (("text" in body) != ("content" in body)) if valid else False
        if valid:
            if "text" in body:
                valid = isinstance(text, str)
            else:
                valid = isinstance(content, list) and all(
                    isinstance(p, dict)
                    and set(p) == {"type", "text"}
                    and p["type"] == "text"
                    and isinstance(p["text"], str)
                    for p in content
                )
        valid = (
            valid
            and isinstance(overrides, dict)
            and set(overrides)
            <= {
                "backend_id",
                "max_steps",
            }
        )
        if valid and "recipient_ids" in body:
            valid = (
                isinstance(recipient_ids, list)
                and bool(recipient_ids)
                and all(
                    isinstance(item, str) and _OPAQUE_ID.fullmatch(item) for item in recipient_ids
                )
                and len(set(recipient_ids)) == len(recipient_ids)
            )
        if valid:
            valid = (
                "backend_id" not in overrides
                or isinstance(overrides["backend_id"], str)
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", overrides["backend_id"]) is not None
            ) and (
                "max_steps" not in overrides
                or type(overrides["max_steps"]) is int
                and overrides["max_steps"] >= 1
            )
        if not valid:
            return _command_validation_problem(request, "invalid turn input")
        actor = _viewer_author()
        backend_id = overrides.get("backend_id")
        max_steps = overrides.get("max_steps")
        if text is not None:
            submission = classify_session_input(text)
            if isinstance(submission, CommandInput):
                if overrides or recipient_ids is not None or group_mentions:
                    return _command_validation_problem(
                        request, "command input does not accept turn overrides or recipients"
                    )
                try:
                    accepted = await commands.admit(session_id, actor, submission)
                except SessionNotFound:
                    return _session_not_found_problem(request, session_id)
                except UnknownCommand:
                    return _session_command_not_found(request, submission.name)
                except (SessionBusy, SessionConflict) as exc:
                    return await _session_command_busy(request, session_id, exc)
                except ValueError as exc:
                    return _command_validation_problem(request, str(exc))
                receipt = _command_receipt(accepted)
                headers = {}
                if accepted.turn is not None:
                    headers["location"] = f"/v1/sessions/{session_id}/turns/{accepted.turn.id}"
                return _json_response(request, receipt, status=202, headers=headers)
            text = submission
        parts = (
            (TextPart(text),) if text is not None else tuple(TextPart(p["text"]) for p in content)
        )
        user_message = UserMessage(id=ids.new_id(), content=parts, author=actor)
        try:
            turn = await runner.start_turn(
                session_id,
                user_message,
                backend_id=backend_id,
                max_steps=max_steps,
                recipient_ids=recipient_ids,
                group_mentions=group_mentions,
            )
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        except SessionConflict:
            active = await runner.active_turn_for_session(session_id)
            try:
                session = await store.get(session_id)
                answers_pending = len(session.agent_participants) > 1
            except SessionNotFound:
                answers_pending = False
            return _problem_response(
                request,
                typ=(
                    "https://aodev.dev/problems/answers-pending"
                    if answers_pending
                    else "https://aodev.dev/problems/session-busy"
                ),
                title="Answers pending" if answers_pending else "Session busy",
                status=409,
                code="answers_pending" if answers_pending else "session_busy",
                detail=(
                    f"A turn ({active.id if active else 'unknown'}) is already running "
                    f"on this session."
                ),
                errors=["turn_id"],
            )
        except ParticipantReferenceError:
            return _command_validation_problem(request, "recipient is not a session member")
        except ValueError as exc:
            return _command_validation_problem(request, str(exc))
        except KeyError as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-not-found",
                title="Backend not found",
                status=404,
                code="backend_not_found",
                detail=str(exc),
            )
        headers = {"location": f"/v1/sessions/{session_id}/turns/{turn.id}"}
        dto = turn_to_dto(turn)
        return _json_response(
            request,
            dto.model_dump(mode="json", exclude={"source"} if dto.source is None else None),
            status=202,
            headers=headers,
        )

    # -- user input --------------------------------------------------------

    def _session_not_found_problem(request: Request, session_id: str) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/session-not-found",
            title="Session not found",
            status=404,
            code="session_not_found",
            detail=f"No session exists with id {session_id!r}.",
        )

    def _change_plan_not_found(request: Request) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/change-plan-not-found",
            title="Change plan not found",
            status=404,
            code="change_plan_not_found",
        )

    async def list_change_plans(request: Request) -> Response:
        assert plan_store is not None
        reviewer_id = _viewer_author().id
        session_id = request.path_params.get("session_id")
        configuration = request.url.path.endswith("/configuration-plans")
        if session_id is not None:
            if _OPAQUE_ID.fullmatch(session_id) is None:
                return _agent_validation_problem(request, "invalid session ID", ["session_id"])
            try:
                await store.get(session_id)
            except SessionNotFound:
                return _session_not_found_problem(request, session_id)
        try:
            status_filter = request.query_params.get("status", "pending_review")
            if status_filter == "all" and (session_id is not None or configuration):
                status = None
            elif status_filter in ("pending_review", "applied"):
                status = ChangePlanStatus(status_filter)
            elif configuration and status_filter == "declined":
                status = ChangePlanStatus.DECLINED
            else:
                raise ValueError("unsupported change plan filter")
            limit = int(request.query_params.get("limit", "50"))
            binding = (
                reviewer_id,
                session_id,
                status_filter,
                "configuration" if configuration else "legacy",
            )
            cursor = request.query_params.get("cursor")
            page = await plan_store.list_change_plans_page(
                reviewer_id,
                status,
                session_id=session_id,
                limit=limit,
                cursor=None if cursor is None else plan_cursor.decode(cursor, binding),
                configuration=configuration,
            )
        except ValueError:
            return _agent_validation_problem(request, "invalid status, limit or cursor", [])
        return _json_response(
            request,
            {
                "items": [plan_metadata(item) for item in page.items],
                "next_cursor": None
                if page.cursor is None
                else plan_cursor.encode(page.cursor, binding),
            },
        )

    async def get_change_plan(request: Request) -> Response:
        assert plan_store is not None and plan_service is not None
        plan_id = request.path_params["plan_id"]
        if _OPAQUE_ID.fullmatch(plan_id) is None:
            return _agent_validation_problem(request, "invalid change plan ID", ["plan_id"])
        configuration = request.url.path.startswith("/v1/configuration-plans/")
        detail = await plan_store.get_change_plan(
            plan_id, _viewer_author().id, configuration=configuration
        )
        if detail is None:
            return _change_plan_not_found(request)
        if configuration:
            result = configuration_plan_detail(detail)
            if detail.status is ChangePlanStatus.PENDING_REVIEW:
                result["conflict_preview"] = await runner.configuration_plan_preview(detail.plan)
            return _json_response(request, result)
        if detail.status is not ChangePlanStatus.PENDING_REVIEW:
            return _json_response(request, plan_detail(detail))
        plan = ChangePlan.parse(json.loads(detail.plan.payload_json))
        result = plan_detail(detail, plan)
        context = await runner.change_plan_application_context(detail.plan)
        result["conflict_preview"] = await plan_service.preview(detail.plan, plan, context)
        return _json_response(request, result)

    async def decide_change_plan(request: Request) -> Response:
        assert plan_store is not None and plan_service is not None
        plan_id = request.path_params["plan_id"]
        if _OPAQUE_ID.fullmatch(plan_id) is None:
            return _agent_validation_problem(request, "invalid change plan ID", ["plan_id"])
        async for chunk in request.stream():
            if chunk:
                return _agent_validation_problem(request, "change plan decisions take no body", [])
        reviewer = _viewer_author()
        reviewer_id = reviewer.id
        configuration = request.url.path.startswith("/v1/configuration-plans/")
        if reviewer.kind != "human":
            return _change_plan_not_found(request)
        if request.url.path.endswith("/apply"):
            detail = await plan_service.apply_reviewed(
                plan_id,
                reviewer,
                runner.change_plan_application_context,
                configuration=configuration,
                configuration_context=runner.configuration_application_context,
            )
            if detail is not None:
                return _json_response(
                    request,
                    configuration_plan_detail(detail) if configuration else plan_detail(detail),
                )
        elif await plan_store.decline_change_plan(
            plan_id, reviewer_id, configuration=configuration
        ):
            detail = await plan_store.get_change_plan(
                plan_id, reviewer_id, configuration=configuration
            )
            assert detail is not None
            return _json_response(
                request, configuration_plan_detail(detail) if configuration else plan_detail(detail)
            )
        if (
            await plan_store.get_change_plan(plan_id, reviewer_id, configuration=configuration)
            is None
        ):
            return _change_plan_not_found(request)
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/change-plan-not-pending",
            title="Change plan no longer accepts this decision",
            status=409,
            code="change_plan_not_pending",
        )

    async def stream_session_events(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        if _OPAQUE_ID.fullmatch(session_id) is None:
            return _agent_validation_problem(request, "invalid session ID", ["session_id"])
        actor = _viewer_author()
        reviewer_id = actor.id
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        cursor = request.headers.get("last-event-id")
        initial: tuple = ()
        if cursor is None:
            after = await store.latest_session_feed_event(session_id, reviewer_id)
        else:
            if (
                re.fullmatch(r"[1-9a-f][0-9a-f]{0,15}", cursor) is None
                or (after := int(cursor, 16)) > 2**63 - 1
            ):
                return _agent_validation_problem(
                    request, "invalid Last-Event-ID", ["Last-Event-ID"]
                )
            cutoff = clock.now() - timedelta(seconds=settings.event_retention_seconds)
            replay = await store.list_session_feed_events(
                session_id, reviewer_id, after=after, retained_since=cutoff
            )
            if replay is None:
                return _problem_response(
                    request,
                    typ="https://aodev.dev/problems/events-expired",
                    title="Events expired",
                    status=410,
                    code="events_expired",
                    detail="Open a fresh session stream and read the pending list and plan detail.",
                )
            initial = replay

        def _change_plan_frame(event) -> str:
            event_type = _CHANGE_PLAN_EVENT_TYPES[event.status]
            if event.configuration:
                event_type = event_type.replace("change_plan.", "configuration_plan.", 1)
            return _sse_frame(
                event_type,
                format(event.sequence, "x"),
                {
                    "type": event_type,
                    "plan_id": event.plan_id,
                    "session_id": event.session_id,
                    "turn_id": event.turn_id,
                    "status": event.status.value,
                    **(
                        {"participant_id": event.participant_id}
                        if event.participant_id is not None
                        else {}
                    ),
                },
            )

        async def _command_session_event_dto(event: CommandSessionEvent) -> dict[str, Any]:
            invocation = event.invocation
            base = {
                "session_id": invocation.session_id,
                "created_at": invocation.created_at,
                "invocation_id": invocation.id,
                "name": invocation.name,
            }
            result = invocation.result
            if (
                result is not None
                and result.resource is not None
                and not await _can_read_resource(actor, session, result.resource)
            ):
                result = CommandResult("forbidden", "Command result is unavailable.")
            if event.type == "command.invoked":
                if invocation.source == "system":
                    item = {
                        **base,
                        "type": "command.invoked",
                        "kind": "system",
                        "source": "system",
                        "status": "running",
                    }
                else:
                    item = {
                        **base,
                        "type": "command.invoked",
                        "kind": "template",
                        "source": invocation.source,
                        "turn_id": invocation.turn_id,
                        "user_message_id": invocation.user_message_id,
                    }
                    if invocation.participant_id is not None:
                        item["participant_id"] = invocation.participant_id
            elif event.type == "command.completed":
                item = {
                    **base,
                    "type": "command.completed",
                    "kind": "system",
                    "source": "system",
                    "status": "done",
                }
            else:
                item = {
                    **base,
                    "type": "command.failed",
                    "kind": "system",
                    "source": "system",
                    "status": "failed",
                }
            if result is not None:
                payload: dict[str, Any] = {"code": result.code, "detail": result.detail}
                if result.data:
                    payload["data"] = dict(result.data)
                item["result"] = session_event_models.CommandOutcome.model_validate(
                    payload
                ).model_dump(mode="json")
            return session_event_models.CommandSessionEvent.model_validate(item).model_dump(
                mode="json", exclude_unset=True
            )

        async def event_generator() -> AsyncIterator[str]:
            yield _heartbeat_frame()
            heartbeat_at = time.monotonic() + 10
            position = after
            batch = initial
            while True:
                if time.monotonic() >= heartbeat_at:
                    yield _heartbeat_frame()
                    heartbeat_at = time.monotonic() + 10
                for event in batch:
                    position = event.sequence
                    if isinstance(event, BoardSessionEvent):
                        data = session_event_models.BoardSessionEvent(
                            type="board.updated",
                            session_id=event.session_id,
                            project_id=event.project_id,
                        ).model_dump(mode="json")
                        yield _sse_frame("board.updated", format(position, "x"), data)
                    elif isinstance(event, OpenSpecSessionEvent):
                        data = session_event_models.OpenSpecSessionEvent(
                            type="openspec.updated",
                            session_id=event.session_id,
                            project_id=event.project_id,
                        ).model_dump(mode="json")
                        yield _sse_frame("openspec.updated", format(position, "x"), data)
                    elif isinstance(event, CommandSessionEvent):
                        data = await _command_session_event_dto(event)
                        yield _sse_frame(event.type, format(position, "x"), data)
                    else:
                        yield _change_plan_frame(event)
                batch = (
                    await store.list_session_feed_events(session_id, reviewer_id, after=position)
                    or ()
                )
                if not batch:
                    await asyncio.sleep(1)

        return StreamingResponse(
            event_generator(), media_type="text/event-stream", headers=_sse_headers(request)
        )

    def _user_input_validation_problem(request: Request, detail: str) -> JSONResponse:
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/validation-error",
            title="Validation error",
            status=400,
            code="validation_error",
            detail=detail,
            errors=["answers"],
        )

    async def _user_input_unavailable_problem(
        request: Request, session_id: str, request_id: str
    ) -> JSONResponse:
        """409 for a request this caller could act on that is resolved, 404 otherwise."""
        record = (
            await store.get_user_input_resolution(session_id, request_id)
            if user_input_supported
            else None
        )
        if record is not None and record.actor == _viewer_author():
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/user-input-not-pending",
                title="User input not pending",
                status=409,
                code="user_input_not_pending",
                detail="The request was already answered, dismissed or cancelled.",
            )
        return _problem_response(
            request,
            typ="https://aodev.dev/problems/user-input-not-found",
            title="User input request not found",
            status=404,
            code="user_input_not_found",
            detail=f"No pending request {request_id!r} is visible to this caller.",
        )

    async def _pending_for_caller(session_id: str):
        """The pending wait the caller may act on, or None.

        The pending request is disclosed only to the viewer bound to the wait;
        other callers see no question or option data.
        """
        if not user_input_supported:
            return None
        checkpoint = await runner.get_user_input(session_id)
        if checkpoint is None or checkpoint.phase is not UserInputPhase.pending:
            return None
        if checkpoint.actor != _viewer_author():
            return None
        return checkpoint

    async def _waiting_for_user(session_id: str) -> bool | None:
        """True while a pending wait is visible to the caller.

        Returns None when the user-input capability is unsupported, so the
        session representation omits the field entirely.
        """
        if not user_input_supported:
            return None
        checkpoint = await runner.get_user_input(session_id)
        if checkpoint is None or checkpoint.phase is not UserInputPhase.pending:
            return False
        return checkpoint.actor == _viewer_author()

    async def list_pending_user_input(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        try:
            await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        checkpoint = await _pending_for_caller(session_id)
        items = [] if checkpoint is None else [user_input_request_to_json(checkpoint)]
        return _json_response(request, {"items": items})

    async def answer_user_input(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        session_id = request.path_params["session_id"]
        request_id = request.path_params["request_id"]
        try:
            await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        checkpoint = await _pending_for_caller(session_id)
        if checkpoint is None or checkpoint.request.id != request_id:
            return await _user_input_unavailable_problem(request, session_id, request_id)
        try:
            body = await request.json()
        except Exception:
            return _user_input_validation_problem(request, "invalid JSON body")
        if not isinstance(body, dict) or set(body) != {"answers"}:
            return _user_input_validation_problem(
                request, "answer body must carry exactly an answers array"
            )
        try:
            answer = parse_user_input_submission(
                checkpoint.request,
                {"request_id": request_id, "answers": body["answers"]},
            )
        except ValueError as exc:
            return _user_input_validation_problem(request, str(exc))
        result = await runner.submit_user_input(
            session_id, checkpoint.turn_id, request_id, answer, _viewer_author()
        )
        if result is None:
            # Raced with a competing resolution.
            return await _user_input_unavailable_problem(request, session_id, request_id)
        return _json_response(
            request,
            {"request_id": request_id, "turn_id": checkpoint.turn_id, "outcome": "answered"},
            status=202,
        )

    async def dismiss_user_input(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        session_id = request.path_params["session_id"]
        request_id = request.path_params["request_id"]
        try:
            await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        checkpoint = await _pending_for_caller(session_id)
        if checkpoint is None or checkpoint.request.id != request_id:
            return await _user_input_unavailable_problem(request, session_id, request_id)
        result = await runner.dismiss_user_input(
            session_id, checkpoint.turn_id, request_id, _viewer_author()
        )
        if result is None:
            # Raced with a competing resolution.
            return await _user_input_unavailable_problem(request, session_id, request_id)
        return _json_response(
            request,
            {"request_id": request_id, "turn_id": checkpoint.turn_id, "outcome": "dismissed"},
            status=202,
        )

    async def list_tool_approvals(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        items = [
            {
                "id": item.id,
                "participant_id": item.participant_id,
                "tool_id": item.tool_id,
                "tool_name": item.tool_name,
                "created_at": item.created_at,
            }
            for item in await runner.list_tool_approvals(session_id)
        ]
        return _json_response(request, {"items": items})

    async def list_pending_tool_approval_requests(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        items = [
            tool_approval_request_to_json(item)
            for item in await runner.list_pending_tool_approval_requests(session_id)
        ]
        return _json_response(request, {"items": items})

    async def list_board_edit_reviews(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        if not board_edits_supported or not isinstance(store, BoardEditStore):
            return _session_not_found_problem(request, session_id)
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        cursor = request.query_params.get("cursor")
        if cursor is not None and _OPAQUE_ID.fullmatch(cursor) is None:
            return _user_input_validation_problem(request, "invalid board edit review cursor")
        try:
            limit = int(request.query_params.get("limit", "50"))
            page = await store.list_board_edit_reviews(session_id, limit, cursor)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        except ValueError as exc:
            return _user_input_validation_problem(request, str(exc))
        return _json_response(
            request,
            {
                "items": [
                    {**asdict(review), "resolved_at": review.resolved_at.replace("+00:00", "Z")}
                    for review in page.items
                ],
                "next_cursor": page.cursor,
            },
        )

    async def answer_tool_approval(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        session_id = request.path_params["session_id"]
        request_id = request.path_params["request_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        try:
            body = ToolApprovalAnswer.model_validate(await request.json())
            if "preview_id" in body.model_fields_set and body.preview_id is None:
                raise ValueError("preview_id must be an opaque identifier")
        except Exception as exc:
            return _user_input_validation_problem(request, str(exc))
        try:
            resolution = await runner.answer_tool_approval(
                session_id,
                request_id,
                body.decision.value,
                preview_id=body.preview_id,
                user=_viewer_author(),
            )
        except ToolApprovalDecisionConflict as exc:
            code = (
                "tool_approval_ineligible"
                if "eligible" in str(exc)
                else "tool_approval_not_pending"
            )
            return _problem_response(
                request,
                typ=f"https://aodev.dev/problems/{code.replace('_', '-')}",
                title="Tool approval request not pending",
                status=409,
                code=code,
                detail=str(exc),
            )
        except BoardDependencyCycle as exc:
            cycle = cycle_payload(exc)
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/board-dependency-cycle",
                title="Dependency would create a cycle",
                status=409,
                code=cycle["code"],
                detail="The reviewed dependency now closes a directed cycle.",
                cycle=tuple(cycle["cycle"]),
            )
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        except ValueError as exc:
            return _user_input_validation_problem(request, str(exc))
        if resolution is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/tool-approval-request-not-found",
                title="Tool approval request not found",
                status=404,
                code="tool_approval_request_not_found",
                detail="The request is not visible or is no longer actionable.",
            )
        return _json_response(
            request,
            {
                "request_id": resolution.request_id,
                "turn_id": resolution.turn_id,
                "outcome": resolution.outcome,
                **({"edit_outcome": resolution.edit_outcome} if resolution.edit_outcome else {}),
                **(
                    {
                        "artifact_preview": artifact_preview_payload(resolution.artifact_preview),
                        "artifact_outcome": resolution.artifact_outcome.value,
                    }
                    if resolution.artifact_preview is not None
                    and resolution.artifact_outcome is not None
                    else {}
                ),
                **(
                    {
                        "relation_preview": relation_preview_payload(resolution.relation_preview),
                        "relation_outcome": resolution.relation_outcome.value,
                    }
                    if resolution.relation_outcome is not None
                    and resolution.relation_preview is not None
                    else {}
                ),
                **(
                    {"approval_id": resolution.approval_id}
                    if resolution.approval_id is not None
                    else {}
                ),
            },
            status=202,
        )

    async def revoke_tool_approval(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        approval_id = request.path_params["approval_id"]
        try:
            session = await store.get(session_id)
        except SessionNotFound:
            return _session_not_found_problem(request, session_id)
        if not await _can_access_session(_viewer_author(), session):
            return _session_not_found_problem(request, session_id)
        if not await runner.revoke_tool_approval(session_id, approval_id):
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/tool-approval-not-found",
                title="Tool approval not found",
                status=404,
                code="tool_approval_not_found",
                detail="No active approval with that identifier exists in this session.",
            )
        return Response(status_code=204)

    async def _session_skill_names(session: Session) -> dict[str, str]:
        """Resolve the current display names for a session's Skill IDs.

        Older assistant messages may carry a ``load_skill`` call without a
        persisted label. The read path uses the same workspace and built-in
        discovery as a live turn so those rows still name their Skill without
        rewriting stored history.
        """
        names = (
            {skill.id: skill.name for skill in session.agent.skills}
            if session.agent is not None
            else {}
        )
        try:
            workspace_roots = project_workspace_roots(resolved_skill_context, skill_workspace_roots)
            context = await session_skill_context(
                store, session, resolved_skill_context, workspace_roots
            )
            disk = discover_context_skills(context)
            built_in = discover_built_in_skills(built_in_skill_roots)
        except Exception:
            logger.debug("skill label resolution failed session={}", session.id)
            return names
        names.update({item.skill.id: item.skill.name for item in (*disk, *built_in)})
        return names

    def _with_resolved_skill_labels(message: Message, names: Mapping[str, str]) -> Message:
        if not names or not isinstance(message, AssistantMessage):
            return message
        calls: list[ToolCall] = []
        changed = False
        for call in message.tool_calls:
            if call.label is None and call.name == "load_skill":
                skill_id = call.arguments.get("skill_id")
                label = names.get(skill_id) if isinstance(skill_id, str) else None
                if label:
                    calls.append(replace(call, label=label))
                    changed = True
                    continue
            calls.append(call)
        return replace(message, tool_calls=tuple(calls)) if changed else message

    async def list_messages(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        limit = int(request.query_params.get("limit", 50))
        if limit < 1 or limit > 200:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/validation-error",
                title="Validation error",
                status=400,
                code="validation_error",
                detail="limit must be between 1 and 200",
                errors=["limit"],
            )
        limit = min(limit, 200)
        cursor = request.query_params.get("cursor")
        try:
            # Resolve current agent labels; message authors remain stored metadata.
            session = await store.get(session_id)
            page = await store.list_messages(session_id, limit, cursor, visible_only=True)
        except SessionNotFound:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-not-found",
                title="Session not found",
                status=404,
                code="session_not_found",
                detail=f"No session exists with id {session_id!r}.",
            )
        needs_skill_names = any(
            isinstance(message, AssistantMessage)
            and any(call.name == "load_skill" and call.label is None for call in message.tool_calls)
            for message in page.items
        )
        skill_names = await _session_skill_names(session) if needs_skill_names else {}
        items = [
            message_to_dto(
                _with_resolved_skill_labels(message, skill_names),
                agent=session.agent,
                include_command=True,
            ).model_dump(mode="json", exclude_none=True)
            for message in page.items
        ]
        return _json_response(request, {"items": items, "next_cursor": page.cursor})

    async def list_session_backend_errors(request: Request) -> Response:
        session_id = request.path_params["session_id"]
        if not backend_error_history_supported:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/not-found",
                title="Not found",
                status=404,
                code="not_found",
            )
        try:
            limit = int(request.query_params.get("limit", "50"))
        except ValueError:
            return _agent_validation_problem(request, "limit must be an integer", ["limit"])
        if not 1 <= limit <= 200:
            return _agent_validation_problem(request, "limit must be between 1 and 200", ["limit"])
        cursor = request.query_params.get("cursor")
        if cursor is not None and (
            len(cursor) > 1024 or re.fullmatch(r"[A-Za-z0-9_-]+", cursor) is None
        ):
            return _agent_validation_problem(request, "invalid cursor", ["cursor"])
        try:
            session = await store.get(session_id)
            if not await _can_access_session(_viewer_author(), session):
                return _problem_response(
                    request,
                    typ="https://aodev.dev/problems/session-not-found",
                    title="Session not found",
                    status=404,
                    code="session_not_found",
                )
            page = await store.list_backend_errors(session_id, limit, cursor)
        except SessionNotFound:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-not-found",
                title="Session not found",
                status=404,
                code="session_not_found",
            )
        except ValueError:
            return _agent_validation_problem(request, "invalid cursor", ["cursor"])

        safe_details = {
            "unavailable": "The inference backend is unavailable.",
            "timeout": "The inference backend request timed out.",
            "model_required": "The selected inference backend requires a model.",
            "model_not_found": "The selected model was not found.",
            "rejected": "The inference backend rejected the request.",
            "server_error": "The inference backend could not complete the request.",
            "bad_response": "The inference backend returned an invalid response.",
            "load_failed": "The inference backend could not load the model.",
            "context_length_exceeded": "The request exceeded the model context limit.",
            "rate_limited": "The inference backend rate limit was reached.",
            "refused": "The inference backend refused the request.",
            "unsupported_language": "The inference backend does not support this request.",
        }
        return _json_response(
            request,
            {
                "items": [
                    {
                        "turn_id": item.turn_id,
                        "reason": "backend_error",
                        "detail": safe_details.get(
                            item.error_kind, "The inference backend could not complete the request."
                        ),
                        "finished_at": item.finished_at,
                        "after_message_id": item.after_message_id,
                        **({"participant_id": item.participant_id} if item.participant_id else {}),
                        **({"error_kind": item.error_kind} if item.error_kind else {}),
                        **({"source": asdict(item.source)} if item.source else {}),
                    }
                    for item in page.items
                ],
                "next_cursor": page.cursor,
            },
        )

    async def create_turn(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        session_id = request.path_params["session_id"]
        try:
            body = await request.json()
        except Exception:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/validation-error",
                title="Validation error",
                status=400,
                code="validation_error",
                detail="invalid JSON body",
            )
        valid = isinstance(body, dict) and set(body) <= {
            "text",
            "content",
            "overrides",
            "recipient_ids",
            "group_mentions",
        }
        valid = valid and (("text" in body) != ("content" in body))
        text = body.get("text") if isinstance(body, dict) else None
        content = body.get("content") if isinstance(body, dict) else None
        overrides = body.get("overrides", {}) if isinstance(body, dict) else {}
        recipient_ids = body.get("recipient_ids") if isinstance(body, dict) else None
        group_mentions = body.get("group_mentions", False) if isinstance(body, dict) else False
        valid = valid and type(group_mentions) is bool
        valid = valid and (
            isinstance(text, str)
            if "text" in body
            else (
                isinstance(content, list)
                and all(
                    isinstance(p, dict)
                    and set(p) == {"type", "text"}
                    and p["type"] == "text"
                    and isinstance(p["text"], str)
                    for p in content
                )
            )
        )
        valid = (
            valid and isinstance(overrides, dict) and set(overrides) <= {"backend_id", "max_steps"}
        )
        if valid and "recipient_ids" in body:
            valid = (
                isinstance(recipient_ids, list)
                and bool(recipient_ids)
                and all(
                    isinstance(item, str) and _OPAQUE_ID.fullmatch(item) for item in recipient_ids
                )
                and len(set(recipient_ids)) == len(recipient_ids)
            )
        if valid:
            valid = (
                "backend_id" not in overrides
                or isinstance(overrides["backend_id"], str)
                and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", overrides["backend_id"]) is not None
            ) and (
                "max_steps" not in overrides
                or type(overrides["max_steps"]) is int
                and overrides["max_steps"] >= 1
            )
        if not valid:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/validation-error",
                title="Validation error",
                status=400,
                code="validation_error",
                detail="invalid turn input",
            )
        parts = (
            (TextPart(text),) if text is not None else tuple(TextPart(p["text"]) for p in content)
        )
        backend_id = overrides.get("backend_id")
        max_steps = overrides.get("max_steps")
        user_message = UserMessage(id=ids.new_id(), content=parts, author=_viewer_author())
        try:
            turn = await runner.start_turn(
                session_id,
                user_message,
                backend_id=backend_id,
                max_steps=max_steps,
                recipient_ids=recipient_ids,
                group_mentions=group_mentions,
            )
        except SessionNotFound:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/session-not-found",
                title="Session not found",
                status=404,
                code="session_not_found",
                detail=f"No session exists with id {session_id!r}.",
            )
        except SessionConflict:
            active = await runner.active_turn_for_session(session_id)
            try:
                session = await store.get(session_id)
                answers_pending = len(session.agent_participants) > 1
            except SessionNotFound:
                answers_pending = False
            return _problem_response(
                request,
                typ=(
                    "https://aodev.dev/problems/answers-pending"
                    if answers_pending
                    else "https://aodev.dev/problems/session-busy"
                ),
                title="Answers pending" if answers_pending else "Session busy",
                status=409,
                code="answers_pending" if answers_pending else "session_busy",
                detail=(
                    f"A turn ({active.id if active else 'unknown'}) is already running "
                    f"on this session."
                ),
                errors=["turn_id"],
            )
        except ParticipantReferenceError:
            return _command_validation_problem(request, "recipient is not a session member")
        except ValueError as exc:
            return _command_validation_problem(request, str(exc))
        except KeyError as exc:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/backend-not-found",
                title="Backend not found",
                status=404,
                code="backend_not_found",
                detail=str(exc),
            )
        headers = {"location": f"/v1/sessions/{session_id}/turns/{turn.id}"}
        return _json_response(
            request,
            {
                "id": turn.id,
                "session_id": turn.session_id,
                "status": turn.status,
                "user_message_id": turn.input_message_id,
                "started_at": turn.started_at,
                **(
                    {"participant_id": turn.participant_id}
                    if turn.participant_id is not None
                    else {}
                ),
            },
            status=202,
            headers=headers,
        )

    async def get_turn(request: Request) -> Response:
        turn_id = request.path_params["turn_id"]
        turn = await runner.get_turn(turn_id)
        if turn is None or turn.session_id != request.path_params["session_id"]:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/turn-not-found",
                title="Turn not found",
                status=404,
                code="turn_not_found",
                detail=f"No turn exists with id {turn_id!r}.",
            )
        return _turn_response(request, turn)

    async def cancel_turn(request: Request) -> Response:
        turn_id = request.path_params["turn_id"]
        current = await runner.get_turn(turn_id)
        if current is not None and current.session_id == request.path_params["session_id"]:
            if (blocked := await _reject_worker_input(request)) is not None:
                return blocked
            turn = await runner.cancel_turn(turn_id)
        else:
            turn = None
        if turn is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/turn-not-found",
                title="Turn not found",
                status=404,
                code="turn_not_found",
                detail=f"No turn exists with id {turn_id!r}.",
            )
        return _turn_response(request, turn)

    async def cancel_message_turns(request: Request) -> Response:
        if (blocked := await _reject_worker_input(request)) is not None:
            return blocked
        session_id = request.path_params["session_id"]
        message_id = request.path_params["message_id"]
        try:
            session = await runner.stop_group_message(session_id, message_id)
        except SessionNotFound:
            session = None
        if session is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/message-not-found",
                title="Message not found",
                status=404,
                code="message_not_found",
                detail=f"No message exists with id {message_id!r} in this session.",
            )
        return _json_response(request, await _session_detail(session))

    async def stream_turn_events(request: Request) -> Response:
        turn_id = request.path_params["turn_id"]
        turn = await runner.get_turn(turn_id)
        if turn is not None and turn.session_id != request.path_params["session_id"]:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/turn-not-found",
                title="Turn not found",
                status=404,
                code="turn_not_found",
                detail=f"No turn exists with id {turn_id!r} in this session.",
            )
        try:
            last_event_id = int(request.headers.get("last-event-id", "0") or "0")
        except ValueError:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/events-expired",
                title="Events Expired",
                status=410,
                code="events_expired",
                detail="invalid Last-Event-ID",
            )
        # Validate the cursor before opening the response: a replay range
        # discarded by a restart can never be served.
        if (turn is not None and not runner.has_event_stream(turn_id)) or (
            last_event_id > 0 and await runner.expired_replay(turn_id, last_event_id)
        ):
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/events-expired",
                title="Events Expired",
                status=410,
                code="events_expired",
                detail=(
                    "The requested event history is no longer retained. "
                    "Open a fresh stream and read pending input."
                ),
            )

        async def event_generator() -> AsyncIterator[bytes]:
            try:
                async for item in runner.stream_events(turn_id, last_event_id):
                    if item is None:
                        # Keep the stream open with heartbeats while the turn
                        # waits for user input.
                        yield _heartbeat_frame().encode()
                        continue
                    seq, event = item
                    yield _sse_frame(event.type.value, seq, event).encode()
            except KeyError:
                yield _sse_frame(
                    "turn.failed",
                    0,
                    {"turn": {"id": turn_id, "status": "failed", "reason": "turn_not_found"}},
                ).encode()

        return StreamingResponse(
            event_generator(), media_type="text/event-stream", headers=_sse_headers(request)
        )

    async def static_file(request: Request) -> Response:
        file = _web_file(settings.web_dir, request.url.path)
        if file is None:
            return _problem_response(
                request,
                typ="https://aodev.dev/problems/not-found",
                title="Not found",
                status=404,
                code="not_found",
            )
        return FileResponse(
            file,
            headers={
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'none'; "
                    "connect-src 'self' http: https:; base-uri 'none'; object-src 'none'; "
                    "frame-ancestors 'none'"
                )
            },
        )

    async def web_config(request: Request) -> Response:
        """Return the selected public UI palette as a same-origin bootstrap."""
        script = (
            "document.documentElement.dataset.palette = "
            f"{json.dumps(settings.web_palette, ensure_ascii=False)};\n"
        )
        return Response(
            script,
            media_type="application/javascript",
            headers={
                "cache-control": "no-store",
                "content-security-policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'none'; "
                    "connect-src 'self' http: https:; base-uri 'none'; object-src 'none'; "
                    "frame-ancestors 'none'"
                ),
            },
        )

    routes = [
        Route("/v1/info", get_info, methods=["GET"]),
        Route("/v1/me", get_me, methods=["GET"]),
        Route("/v1/inventory", get_inventory, methods=["GET"]),
        Route("/v1/system/config", get_system_config, methods=["GET"]),
        Route("/v1/system/config/sources", get_system_config_sources, methods=["GET"]),
        Route("/v1/backends", list_backends, methods=["GET"]),
        Route("/v1/backends/{backend_id}/models", list_backend_models, methods=["GET"]),
        Route("/v1/backends/{backend_id}", get_backend, methods=["GET"]),
        Route("/v1/backends/{backend_id}/check", check_backend, methods=["POST"]),
        Route("/v1/sessions", create_session, methods=["POST"]),
        Route("/v1/sessions", list_sessions, methods=["GET"]),
        Route("/v1/sessions/{session_id}", get_session, methods=["GET"]),
        Route("/v1/sessions/{session_id}", update_session, methods=["PATCH"]),
        Route("/v1/sessions/{session_id}", delete_session, methods=["DELETE"]),
        Route(
            "/v1/sessions/{session_id}/user-input",
            list_pending_user_input,
            methods=["GET"],
        ),
        Route(
            "/v1/sessions/{session_id}/user-input/{request_id}/answer",
            answer_user_input,
            methods=["POST"],
        ),
        Route(
            "/v1/sessions/{session_id}/user-input/{request_id}/dismiss",
            dismiss_user_input,
            methods=["POST"],
        ),
        Route(
            "/v1/sessions/{session_id}/board-edit-reviews",
            list_board_edit_reviews,
            methods=["GET"],
        ),
        Route("/v1/sessions/{session_id}/tool-approvals", list_tool_approvals, methods=["GET"]),
        Route(
            "/v1/sessions/{session_id}/tool-approval-requests",
            list_pending_tool_approval_requests,
            methods=["GET"],
        ),
        Route(
            "/v1/sessions/{session_id}/tool-approvals/{request_id}/answer",
            answer_tool_approval,
            methods=["POST"],
        ),
        Route(
            "/v1/sessions/{session_id}/tool-approvals/{approval_id}",
            revoke_tool_approval,
            methods=["DELETE"],
        ),
        Route("/v1/sessions/{session_id}/messages", list_messages, methods=["GET"]),
        Route(
            "/v1/sessions/{session_id}/backend-errors",
            list_session_backend_errors,
            methods=["GET"],
        ),
        Route("/v1/sessions/{session_id}/turns", create_turn, methods=["POST"]),
        Route("/v1/sessions/{session_id}/turns/{turn_id}", get_turn, methods=["GET"]),
        Route(
            "/v1/sessions/{session_id}/turns/{turn_id}/events",
            stream_turn_events,
            methods=["GET"],
        ),
        Route(
            "/v1/sessions/{session_id}/turns/{turn_id}/cancel",
            cancel_turn,
            methods=["POST"],
        ),
        Route(
            "/v1/sessions/{session_id}/messages/{message_id}/cancel",
            cancel_message_turns,
            methods=["POST"],
        ),
    ]
    if branch_store is not None:
        routes.extend(
            (
                Route("/v1/sessions/{session_id}/branches", branch_session, methods=["POST"]),
                Route(
                    "/v1/sessions/{session_id}/deletion-preview",
                    preview_session_deletion,
                    methods=["GET"],
                ),
            )
        )

    if delegation_supported:
        routes.append(
            Route(
                "/v1/sessions/{session_id}/assignment/stop",
                stop_delegated_assignment,
                methods=["POST"],
            )
        )

    if session_commands_supported:
        routes.extend(
            [
                Route(
                    "/v1/sessions/{session_id}/commands",
                    list_session_commands,
                    methods=["GET"],
                ),
                Route(
                    "/v1/sessions/{session_id}/commands",
                    invoke_session_command,
                    methods=["POST"],
                ),
                Route(
                    "/v1/sessions/{session_id}/commands/invocations",
                    list_session_command_invocations,
                    methods=["GET"],
                ),
                Route(
                    "/v2/sessions/{session_id}/turns",
                    submit_session_input,
                    methods=["POST"],
                ),
            ]
        )
    if managed_config_store is not None and system_config is not None:
        routes.append(Route("/v1/system/config", patch_system_config, methods=["PATCH"]))

    if memory_supported:
        routes.extend(
            [
                Route("/v2/memory/entries", create_memory_entry_v2, methods=["POST"]),
                Route(
                    "/v2/sessions/{session_id}/memory/entries",
                    create_session_memory_entry_v2,
                    methods=["POST"],
                ),
                Route("/v1/memory/entries", retire_memory_write, methods=["POST"]),
                Route("/v1/memory/entries", list_memory_entries, methods=["GET"]),
                Route("/v1/memory/entries/{entry_id}", get_memory_entry, methods=["GET"]),
                Route("/v2/memory/entries/{entry_id}", update_memory_entry_v2, methods=["PATCH"]),
                Route("/v1/memory/entries/{entry_id}", retire_memory_write, methods=["PATCH"]),
                Route("/v1/memory/entries/{entry_id}", delete_memory_entry, methods=["DELETE"]),
                Route("/v1/memory/search", search_memory_entries, methods=["GET"]),
                Route("/v1/memory/stats", get_memory_stats, methods=["GET"]),
            ]
        )

    if integrations is not None:
        routes.extend(
            [
                Route("/v1/integrations", list_integrations, methods=["GET"]),
                Route("/v1/integrations/{integration_id}", get_integration, methods=["GET"]),
                Route("/v1/integrations/{integration_id}", update_integration, methods=["PATCH"]),
            ]
        )

    if mcp_service is not None:
        routes.extend(McpRoutes(mcp_service, _json_response, _problem_response).routes())

    if agents_supported:
        routes.extend(
            [
                Route("/v2/agents", create_agent, methods=["POST"]),
                Route("/v1/agents", retire_memory_permission_write, methods=["POST"]),
                Route("/v1/agents", list_agents_route, methods=["GET"]),
                Route("/v1/agents/{agent_id}", get_agent, methods=["GET"]),
                Route("/v2/agents/{agent_id}", update_agent, methods=["PATCH"]),
                Route("/v1/agents/{agent_id}", retire_memory_permission_write, methods=["PATCH"]),
                Route("/v1/agents/{agent_id}/archive", archive_agent, methods=["POST"]),
            ]
        )

    if projects_supported:
        collection = "/v1/workspaces/{workspace_id}/projects"
        detail = collection + "/{project_id}"
        routes.extend(
            [
                Route(collection, list_projects_route, methods=["GET"]),
                Route(collection, create_project_route, methods=["POST"]),
                Route(detail, get_project_route, methods=["GET"]),
                Route(detail, update_project_route, methods=["PATCH"]),
                Route(detail, delete_project_route, methods=["DELETE"]),
            ]
        )
        if board_store is not None:
            board = detail + "/board"
            card = board + "/cards/{card_id}"
            routes.extend(
                [
                    Route(board, _board_route(get_board), methods=["GET"]),
                    Route(
                        board + "/columns/{column_id}",
                        _board_route(rename_board_column),
                        methods=["PATCH"],
                    ),
                    Route(board + "/cards", _board_route(create_board_card), methods=["POST"]),
                    Route(card, _board_route(get_board_card), methods=["GET"]),
                    Route(
                        card + "/take",
                        _board_route(take_board_card, retired_workflow=True),
                        methods=["POST"],
                    ),
                    Route(
                        card + "/finish",
                        _board_route(finish_board_card, retired_workflow=True),
                        methods=["POST"],
                    ),
                ]
            )
            if board_artifact_reader is not None:
                routes.append(
                    Route(
                        board + "/openspec/tasks",
                        _board_route(list_board_openspec_tasks),
                        methods=["GET"],
                    )
                )
            if board_work_store is not None:
                routes.append(
                    Route(card + "/results", _board_route(list_board_card_results), methods=["GET"])
                )
            if task_link_store is not None:
                routes.extend(
                    [
                        Route(
                            "/v1/sessions/{session_id}/tasks", list_session_tasks, methods=["GET"]
                        ),
                        Route(
                            "/v1/workspaces/{workspace_id}/board-cards/{card_id}",
                            resolve_board_card_owner,
                            methods=["GET"],
                        ),
                        Route(
                            card + "/sessions", _board_route(list_card_sessions), methods=["GET"]
                        ),
                        Route(
                            card + "/take-into-chat",
                            _board_route(take_into_chat, retired_workflow=True),
                            methods=["POST"],
                        ),
                    ]
                )
            if scenario_runs_supported:
                routes.extend(
                    [
                        Route(
                            board + "/results", _board_route(list_board_results), methods=["GET"]
                        ),
                        Route(
                            board + "/results/{result_id}",
                            _board_route(get_board_result),
                            methods=["GET"],
                        ),
                        Route(
                            card + "/runs/{launch_id}/comments/{comment_id}/close",
                            _board_route(close_board_review_comment),
                            methods=["POST"],
                        ),
                        Route(
                            card + "/runs/{launch_id}/debate/continue",
                            _board_route(continue_board_debate),
                            methods=["POST"],
                        ),
                    ]
                )
            if board_run_skill_store is not None:
                routes.append(
                    Route(
                        board + "/run-skills", _board_route(list_board_run_skills), methods=["GET"]
                    )
                )
            if board_runs_supported:
                routes.extend(
                    [
                        Route(card, _board_route(update_board_card), methods=["PATCH"]),
                        Route(card + "/runs", _board_route(list_board_card_runs), methods=["GET"]),
                        Route(
                            card + "/runs",
                            _board_route(create_board_run, retired_workflow=True),
                            methods=["POST"],
                        ),
                    ]
                )
            if board_work_store is not None:
                v2_card = "/v2/" + card.removeprefix("/v1/")
                routes.extend(
                    [
                        Route(v2_card + "/take", _board_route(start_board_work), methods=["POST"]),
                        Route(
                            v2_card + "/finish", _board_route(finish_board_work), methods=["POST"]
                        ),
                    ]
                )
                if task_link_store is not None:
                    routes.append(
                        Route(
                            v2_card + "/take-into-chat",
                            _board_route(take_into_chat),
                            methods=["POST"],
                        )
                    )
                if board_runs_supported:
                    routes.append(
                        Route(v2_card + "/runs", _board_route(create_board_run), methods=["POST"])
                    )
        if openspec_store is not None:
            openspec = detail + "/openspec"
            change = openspec + "/changes/{change_name}"
            archived = openspec + "/archive/{change_name}"
            routes.extend(
                [
                    Route(openspec, get_openspec_state, methods=["GET"]),
                    Route(openspec + "/resolve", resolve_openspec_reference, methods=["GET"]),
                    Route(change, get_openspec_change, methods=["GET"]),
                    Route(
                        change + "/artifacts/{artifact}",
                        get_openspec_artifact,
                        methods=["GET"],
                    ),
                    Route(
                        change + "/specs/{capability}",
                        get_openspec_delta_spec,
                        methods=["GET"],
                    ),
                    Route(openspec + "/archive", list_openspec_archive, methods=["GET"]),
                    Route(archived, get_openspec_archived_change, methods=["GET"]),
                    Route(
                        archived + "/artifacts/{artifact}",
                        get_openspec_archived_artifact,
                        methods=["GET"],
                    ),
                    Route(
                        archived + "/specs/{capability}",
                        get_openspec_archived_delta_spec,
                        methods=["GET"],
                    ),
                ]
            )

    if role_api is not None:
        routes.extend(role_api.routes(retire_memory_permission_write))

    if skills_supported:
        routes.extend(
            [
                Route("/v1/skills", create_skill, methods=["POST"]),
                Route("/v1/skills", list_skills, methods=["GET"]),
                Route("/v1/skills/{skill_id}", get_skill, methods=["GET"]),
                Route("/v1/skills/{skill_id}", update_skill, methods=["PATCH"]),
                Route("/v1/skills/{skill_id}", delete_skill, methods=["DELETE"]),
            ]
        )

    if skill_install_supported:
        routes.extend(
            [
                Route("/v1/skill-install-targets", list_skill_install_targets, methods=["GET"]),
                Route("/v1/skill-install-previews", create_skill_install_preview, methods=["POST"]),
                Route(
                    "/v1/skill-install-previews/{preview_id}/confirm",
                    confirm_skill_install_preview,
                    methods=["POST"],
                ),
                Route(
                    "/v1/skill-install-previews/{preview_id}",
                    cancel_skill_install_preview,
                    methods=["DELETE"],
                ),
            ]
        )

    if disk_skills_supported:
        routes.append(Route("/v1/disk-skills", list_disk_skills, methods=["GET"]))

    if skill_catalog_supported:
        routes.append(Route("/v1/skill-catalog", list_skill_catalog, methods=["GET"]))

    if plan_store is not None:
        routes.extend(
            [
                Route("/v1/change-plans", list_change_plans, methods=["GET"]),
                Route("/v1/sessions/{session_id}/change-plans", list_change_plans, methods=["GET"]),
                Route("/v1/change-plans/{plan_id}", get_change_plan, methods=["GET"]),
                Route("/v1/change-plans/{plan_id}/apply", decide_change_plan, methods=["POST"]),
                Route("/v1/change-plans/{plan_id}/decline", decide_change_plan, methods=["POST"]),
            ]
        )
        if configuration_review_enabled:
            routes.extend(
                [
                    Route("/v1/configuration-plans", list_change_plans, methods=["GET"]),
                    Route(
                        "/v1/sessions/{session_id}/configuration-plans",
                        list_change_plans,
                        methods=["GET"],
                    ),
                    Route("/v1/configuration-plans/{plan_id}", get_change_plan, methods=["GET"]),
                    Route(
                        "/v1/configuration-plans/{plan_id}/apply",
                        decide_change_plan,
                        methods=["POST"],
                    ),
                    Route(
                        "/v1/configuration-plans/{plan_id}/decline",
                        decide_change_plan,
                        methods=["POST"],
                    ),
                ]
            )

    if plan_store is not None or session_commands_supported:
        routes.append(
            Route("/v1/sessions/{session_id}/events", stream_session_events, methods=["GET"])
        )

    if settings.web_dir:
        routes.append(Route("/web-config.js", web_config, methods=["GET", "HEAD"]))
        routes.append(Route("/{path:path}", static_file, methods=["GET", "HEAD"]))

    middleware = [
        Middleware(_ServerErrorReportingMiddleware),
        Middleware(_RequestLoggingMiddleware),
        Middleware(_RequestSizeMiddleware, max_bytes=settings.max_request_bytes),
        Middleware(_AuthMiddleware, settings=settings, routes=routes),
    ]
    if settings.cors_origins:
        middleware.append(
            Middleware(
                CORSMiddleware,
                allow_origins=list(settings.cors_origins),
                allow_methods=["*"],
                allow_headers=["Authorization", "Content-Type", "Last-Event-ID", "If-Match"],
                expose_headers=[
                    "Location",
                    "X-Request-ID",
                    "ETag",
                    "Memory-Redacted-Kinds",
                ],
            )
        )

    app = Starlette(routes=routes, middleware=middleware, lifespan=_lifespan)
    app.state.runner = runner
    app.state.settings = settings
    return app
