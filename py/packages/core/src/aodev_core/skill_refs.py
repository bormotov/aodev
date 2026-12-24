"""Logical Skill references and durable attachment selectors."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import TYPE_CHECKING
from urllib.parse import quote, unquote

if TYPE_CHECKING:
    from aodev_core.domain import Skill, SkillContext, SkillMetadata

_OPAQUE_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")


def _encode(value: str) -> str:
    if value in {".", ".."}:
        return "%2E" * len(value)
    return quote(value, safe="").replace("~", "%7E")


def built_in_skill_path(name: str) -> str:
    """Return the canonical path for a normalized built-in Skill name."""
    return f"/!/{_encode(name)}"


@dataclass(frozen=True, slots=True)
class SkillRef:
    name: str
    workspace_id: str | None = None
    project_id: str | None = None
    managed_id: str | None = None
    legacy: bool = False
    built_in: bool = False

    def __post_init__(self) -> None:
        if not self.name or self.name != self.name.strip():
            raise ValueError("Skill references require a normalized name")
        for scope_id in (self.workspace_id, self.project_id):
            if scope_id is not None and not _OPAQUE_ID.fullmatch(scope_id):
                raise ValueError("invalid Skill reference identity")
        if self.managed_id is not None and not self.managed_id.strip():
            raise ValueError("invalid managed Skill identity")
        if self.project_id is not None and self.workspace_id is None:
            raise ValueError("a project reference requires a workspace")
        if self.workspace_id is not None and (self.legacy or self.managed_id is not None):
            raise ValueError("a scoped reference cannot have a managed or legacy selector")
        if self.built_in and (
            self.workspace_id is not None
            or self.project_id is not None
            or self.legacy
            or self.managed_id is not None
        ):
            raise ValueError("a built-in reference cannot have a scope or managed selector")

    def __str__(self) -> str:
        name = _encode(self.name)
        if self.built_in:
            return f"/!/{name}"
        if self.managed_id is not None:
            name += f"~{_encode(self.managed_id)}"
        if self.legacy:
            return f"/*/{name}"
        parts = (self.workspace_id, self.project_id, name)
        return "/" + "/".join(part for part in parts if part is not None)

    @classmethod
    def parse(cls, path: str) -> SkillRef:
        parts = path.split("/")
        if len(parts) not in (2, 3, 4) or parts[0]:
            raise ValueError("invalid Skill reference path")
        scopes = parts[1:-1]
        built_in = scopes == ["!"]
        if built_in:
            scopes = []
        legacy = scopes == ["*"]
        if legacy:
            scopes = []
        if any(not _OPAQUE_ID.fullmatch(scope) for scope in scopes):
            raise ValueError("invalid Skill reference scope")
        name, separator, managed_id = parts[-1].partition("~")
        ref = cls(
            unquote(name, errors="strict"),
            workspace_id=scopes[0] if scopes else None,
            project_id=scopes[1] if len(scopes) == 2 else None,
            managed_id=unquote(managed_id, errors="strict") if separator else None,
            legacy=legacy,
            built_in=built_in,
        )
        if str(ref) != path:
            raise ValueError("Skill reference path must use canonical encoding")
        return ref

    def matches_scope(self, context: SkillContext) -> bool:
        if self.workspace_id is None:
            return True
        return self.workspace_id == context.workspace_id and (
            self.project_id is None or self.project_id == context.project_id
        )


def managed_skill_paths(skills: tuple[Skill | SkillMetadata, ...]) -> dict[str, str]:
    names = Counter(skill.name.strip() for skill in skills)
    return {
        skill.id: str(
            SkillRef(
                skill.name.strip(),
                managed_id=skill.id if names[skill.name.strip()] > 1 else None,
            )
        )
        for skill in skills
    }


@dataclass(frozen=True, slots=True)
class SkillAttachment:
    """A stable managed link, a scoped disk path, or a legacy name selector."""

    managed_id: str | None = None
    ref: SkillRef | None = None
    legacy_managed: bool = False

    def __post_init__(self) -> None:
        if self.managed_id is not None:
            if not self.managed_id.strip() or self.ref is not None:
                raise ValueError("a managed Skill attachment requires only a managed ID")
        elif (
            self.ref is None
            or self.ref.managed_id is not None
            or self.legacy_managed
            or (self.ref.workspace_id is None and not self.ref.legacy and not self.ref.built_in)
        ):
            raise ValueError("a Skill attachment requires a disk or legacy name reference")

    @property
    def workspace_id(self) -> str | None:
        return self.ref.workspace_id if self.ref is not None else None


def legacy_attachments(
    skill_names: tuple[str, ...], skill_ids: tuple[str, ...]
) -> tuple[SkillAttachment, ...]:
    return (
        *(SkillAttachment(ref=SkillRef(name.strip(), legacy=True)) for name in skill_names),
        *(SkillAttachment(managed_id=skill_id, legacy_managed=True) for skill_id in skill_ids),
    )
