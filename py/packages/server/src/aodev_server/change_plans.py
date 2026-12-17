"""Structural validation and review data for declarative create plans."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Annotated, Literal, Self

from aodev_core.change_plans import (
    PLAN_BYTE_LIMIT,
    PLAN_ITEM_KEY,
    PLAN_ITEM_LIMIT,
    relative_directory,
)
from aodev_core.memory_redaction import redact_memory_text
from aodev_core.skill_refs import SkillRef
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError

from aodev_server.config_redaction import redact_url_credentials


def _safe_text(value: str) -> str:
    if redact_memory_text(value)[1] or redact_url_credentials(value) != value:
        raise PydanticCustomError("credential", "recognized credential")
    return value


def _identifier(value: str) -> str:
    if value.strip() != value or not value or not value.isprintable():
        raise ValueError("expected an exact identifier")
    return value


def _qualified_skill(value: str) -> str:
    ref = SkillRef.parse(value)
    if ref.legacy:
        raise ValueError("expected a qualified Skill reference")
    _safe_text(ref.name)
    if ref.managed_id is not None:
        _safe_text(ref.managed_id)
    return value


Key = Annotated[str, StringConstraints(pattern=PLAN_ITEM_KEY), AfterValidator(_safe_text)]
Name = Annotated[
    str,
    StringConstraints(min_length=1, max_length=256, strip_whitespace=True),
    AfterValidator(_safe_text),
]
Identifier = Annotated[
    str,
    StringConstraints(max_length=1024),
    AfterValidator(_identifier),
    AfterValidator(_safe_text),
]
Text = Annotated[str, AfterValidator(_safe_text)]
Directory = Annotated[Identifier, AfterValidator(relative_directory)]


class _PlanModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, hide_input_in_errors=True)


class PlanItemRef(_PlanModel):
    kind: Literal["item"]
    key: Key


class ExistingRef(_PlanModel):
    kind: Literal["existing"]
    id: Identifier


class QualifiedSkillRef(_PlanModel):
    kind: Literal["qualified"]
    path: Annotated[Identifier, AfterValidator(_qualified_skill)]


WorkspaceRef = Annotated[PlanItemRef | ExistingRef, Field(discriminator="kind")]
PlanSkillRef = Annotated[PlanItemRef | ExistingRef | QualifiedSkillRef, Field(discriminator="kind")]


class _CreateItem(_PlanModel):
    key: Key
    name: Name


class CreateWorkspace(_CreateItem):
    kind: Literal["workspace"]
    directory: Directory


class CreateProject(_CreateItem):
    kind: Literal["project"]
    workspace: WorkspaceRef
    directory: Directory | None = None


class CreateAgent(_CreateItem):
    kind: Literal["agent"]
    backend_id: Identifier
    model: Identifier | None = None
    system_prompt: Text = ""
    workspace: WorkspaceRef | None
    skills: Annotated[
        tuple[PlanSkillRef, ...], Field(strict=False, max_length=PLAN_ITEM_LIMIT)
    ] = ()


class CreateSkill(_CreateItem):
    kind: Literal["skill"]
    description: Text = ""
    body: Text


CreateItem = Annotated[
    CreateWorkspace | CreateProject | CreateAgent | CreateSkill, Field(discriminator="kind")
]


@dataclass(frozen=True, slots=True)
class PlanDiagnostic:
    code: str
    path: tuple[str | int, ...]


class InvalidChangePlan(Exception):
    def __init__(self, diagnostics: tuple[PlanDiagnostic, ...]) -> None:
        super().__init__("invalid change plan")
        self.diagnostics = diagnostics


class ChangePlan(_PlanModel):
    items: Annotated[
        tuple[CreateItem, ...], Field(strict=False, min_length=1, max_length=PLAN_ITEM_LIMIT)
    ]

    @model_validator(mode="before")
    @classmethod
    def check_size(cls, payload: object) -> object:
        try:
            size = len(
                json.dumps(
                    payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
                ).encode("utf-8")
            )
        except (RecursionError, TypeError, ValueError, OverflowError):
            raise PydanticCustomError("invalid_json", "expected serializable JSON") from None
        if size > PLAN_BYTE_LIMIT:
            raise PydanticCustomError("plan_too_large", "plan exceeds the byte limit")
        return payload

    @model_validator(mode="after")
    def check_links_and_targets(self) -> Self:
        diagnostics: list[PlanDiagnostic] = []
        kind_by_key = {item.key: item.kind for item in self.items}
        keys: set[str] = set()
        targets: set[tuple[object, ...]] = set()
        for index, item in enumerate(self.items):
            path = ("items", index)
            if item.key in keys:
                diagnostics.append(PlanDiagnostic("duplicate_key", (*path, "key")))
            keys.add(item.key)

            workspace = item.workspace if isinstance(item, (CreateProject, CreateAgent)) else None
            if isinstance(workspace, PlanItemRef) and kind_by_key.get(workspace.key) != "workspace":
                diagnostics.append(PlanDiagnostic("invalid_reference", (*path, "workspace")))

            item_targets = [(("name", item.kind, item.name), "name")]
            if isinstance(item, CreateWorkspace):
                item_targets.append((("directory", item.kind, item.directory), "directory"))
            if isinstance(item, CreateProject):
                item_targets = [(("name", item.kind, item.name, workspace), "name")]
                if item.directory is not None:
                    item_targets.append(
                        (("directory", item.kind, item.directory, workspace), "directory")
                    )
            for target, field in item_targets:
                if target in targets:
                    diagnostics.append(PlanDiagnostic("duplicate_target", (*path, field)))
                targets.add(target)

            if isinstance(item, CreateAgent):
                links: set[PlanSkillRef] = set()
                for link_index, link in enumerate(item.skills):
                    link_path = (*path, "skills", link_index)
                    if isinstance(link, PlanItemRef) and kind_by_key.get(link.key) != "skill":
                        diagnostics.append(PlanDiagnostic("invalid_reference", link_path))
                    if link in links:
                        diagnostics.append(PlanDiagnostic("duplicate_reference", link_path))
                    links.add(link)
        if diagnostics:
            raise InvalidChangePlan(tuple(diagnostics))
        return self

    @classmethod
    def parse(cls, payload: object) -> Self:
        try:
            return cls.model_validate(payload)
        except ValidationError as exc:
            diagnostics = tuple(
                _diagnostic(error["type"], error["loc"])
                for error in exc.errors(
                    include_input=False, include_context=False, include_url=False
                )
            )
        raise InvalidChangePlan(diagnostics)

    def review_text(self) -> str:
        """Return a literal plain-text projection for display in a text control."""
        review = json.dumps(self.model_dump(mode="json"), ensure_ascii=False, indent=2)
        return review.translate(str.maketrans({"<": r"\u003c", ">": r"\u003e", "&": r"\u0026"}))


_PATH_FIELDS = {
    "items",
    "workspace",
    "project",
    "agent",
    "skill",
    "kind",
    "key",
    "id",
    "path",
    "name",
    "directory",
    "backend_id",
    "model",
    "system_prompt",
    "skills",
    "description",
    "body",
    "item",
    "existing",
    "qualified",
}


def _diagnostic(code: str, location: tuple[str | int, ...]) -> PlanDiagnostic:
    # Extra field names are attacker-supplied data, even when they look like paths.
    if code == "extra_forbidden":
        location = location[:-1]
    path = tuple(part for part in location if isinstance(part, int) or part in _PATH_FIELDS)
    return PlanDiagnostic(code, path)
