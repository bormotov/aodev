"""Revision-checked managed configuration access for a running server."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from loguru import logger

from aodev_server.config_redaction import audit_value
from aodev_server.config_validation import (
    resolve_memory_path,
    validate_configuration_relationships,
    validate_file_options,
)
from aodev_server.errors import ConfigError
from aodev_server.managed_config import (
    ManagedFileRevision,
    ManagedPublication,
    ManagedRevisionConflict,
    ResolvedConfiguration,
    apply_managed_patch,
    config_options,
    managed_configuration_lock,
    publish_managed_configuration,
    read_managed_revision,
    render_managed_toml,
    resolve_managed_candidate,
)


@dataclass(frozen=True, slots=True)
class StoredOptionChange:
    path: tuple[str, ...]
    before: Any
    after: Any


@dataclass(frozen=True, slots=True)
class ManagedPatchResult:
    etag: str
    changes: tuple[StoredOptionChange, ...]
    publication: ManagedPublication


class ManagedConfigurationStore:
    """Use the same managed destination and lock as the startup resolver."""

    def __init__(
        self, startup: ResolvedConfiguration, *, read_only: bool, auth_enabled: bool
    ) -> None:
        self.startup = startup
        self.path = startup.managed_path
        self.read_only = read_only
        self._auth_enabled = auth_enabled
        self._explicit_paths = tuple(Path(path) for path, _ in startup.explicit_layers)
        self._signing_key = secrets.token_bytes(32)

    def _etag(self, revision: ManagedFileRevision) -> str:
        signer = hmac.new(self._signing_key, digestmod="sha256")
        signer.update(repr(revision.identity).encode("utf-8"))
        if revision.content is not None:
            signer.update(revision.content)
        return f'"{signer.hexdigest()}"'

    def read(self) -> tuple[str, dict[str, Any]]:
        revision = read_managed_revision(self.path)
        managed = revision.parse()
        validate_file_options(managed, verify_paths=False)
        return self._etag(revision), managed

    def validate_patch(
        self, stored: dict[str, Any], body: dict[str, Any]
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Resolve and validate the resulting configuration without writing it."""
        candidate = apply_managed_patch(self.startup, stored, body)
        effective = resolve_managed_candidate(self.startup, candidate)
        validate_configuration_relationships(effective, auth_enabled=self._auth_enabled)
        session_path = Path(effective["storage"].get("path", self.startup.default_db_path))
        memory_path = effective["memory"]["path"]
        resolve_memory_path(memory_path, session_path=session_path)
        staged_path = candidate.get("memory", {}).get("path")
        if staged_path is not None and staged_path != memory_path:
            resolve_memory_path(staged_path, session_path=session_path)
        return candidate, effective

    def patch(self, etag: str, body: Any) -> ManagedPatchResult:
        if self.read_only:
            raise PermissionError("managed configuration is read-only")
        with managed_configuration_lock(self.path):
            revision = read_managed_revision(self.path)
            if not hmac.compare_digest(self._etag(revision).encode("utf-8"), etag.encode("utf-8")):
                raise ManagedRevisionConflict("managed configuration revision did not match")
            stored = revision.parse()
            candidate, _ = self.validate_patch(stored, body)
            before = dict(config_options(stored))
            after = dict(config_options(candidate))
            changes = tuple(
                StoredOptionChange(path, before.get(path), after.get(path))
                for path in sorted(before.keys() | after.keys())
                if not option_values_equal(before.get(path), after.get(path))
            )
            if changes:
                try:
                    content = render_managed_toml(candidate).encode("utf-8")
                    # Verify serialization before replacing the previous revision.
                    ManagedFileRevision(content).parse()
                    publication = publish_managed_configuration(
                        self.path, revision, content, self._explicit_paths
                    )
                except (ConfigError, OSError):
                    logger.info("config write persistence=failed backup=unchanged")
                    raise
            else:
                publication = ManagedPublication(revision, "skipped", "unchanged")
            for change in changes:
                logger.info(
                    "config write option={} old={} new={}",
                    ".".join(change.path),
                    audit_value(change.path, change.before),
                    audit_value(change.path, change.after),
                )
            logger.info(
                "config write persistence={} backup={}", publication.outcome, publication.backup
            )
            return ManagedPatchResult(self._etag(publication.revision), changes, publication)

    @staticmethod
    def revision_digest(revision: ManagedFileRevision) -> str:
        import json

        return hashlib.sha256(
            json.dumps(
                (repr(revision.identity), (revision.content or b"").hex()),
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

    def prepare_plan_write(self, expected: str, body: dict) -> dict[str, str]:
        """Return nonsecret recovery hashes without publishing anything."""
        with managed_configuration_lock(self.path):
            revision = read_managed_revision(self.path)
            if self.read_only or self.revision_digest(revision) != expected:
                raise ManagedRevisionConflict("managed configuration changed")
            candidate, _ = self.validate_patch(revision.parse(), body)
            content = render_managed_toml(candidate).encode("utf-8")
            return {"before": expected, "after": hashlib.sha256(content).hexdigest()}

    def publish_plan_write(self, intent: dict[str, str], body: dict) -> None:
        """Publish once under the file lock, preserving any later external edits."""
        with managed_configuration_lock(self.path):
            revision = read_managed_revision(self.path)
            if self.read_only:
                raise ManagedRevisionConflict("managed configuration is read-only")
            if (
                revision.content is not None
                and hashlib.sha256(revision.content).hexdigest() == intent["after"]
            ):
                return
            if self.revision_digest(revision) != intent["before"]:
                raise ManagedRevisionConflict("managed configuration changed")
            candidate, _ = self.validate_patch(revision.parse(), body)
            content = render_managed_toml(candidate).encode("utf-8")
            if hashlib.sha256(content).hexdigest() != intent["after"]:
                raise ManagedRevisionConflict("managed configuration candidate changed")
            ManagedFileRevision(content).parse()
            publish_managed_configuration(self.path, revision, content, self._explicit_paths)


def option_values_equal(before: Any, after: Any) -> bool:
    """Compare raw values, keeping booleans distinct from TOML numbers."""
    if type(before) is not type(after):
        return False
    if isinstance(before, dict):
        return before.keys() == after.keys() and all(
            option_values_equal(value, after[key]) for key, value in before.items()
        )
    if isinstance(before, list):
        return len(before) == len(after) and all(
            option_values_equal(old, new) for old, new in zip(before, after, strict=True)
        )
    if isinstance(before, float) and before != before:
        return after != after
    return before == after
