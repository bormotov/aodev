"""Compile repository Markdown documentation into the built-in memory artifact.

The compiler is deterministic and language-neutral in its output: a JSONL file
of documentation chunks plus a JSON manifest. Runtime code indexes the output;
it never scans the repository.

See ``docs-memory.toml`` for the build manifest and ``docs/documentation-memory.md`` for the
artifact lifecycle.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FORMAT_VERSION = 1
DEFAULT_MANIFEST = "docs-memory.toml"
DEFAULT_OUTPUT = Path("py/packages/server/src/aodev_server/built_in_documentation")
DEFAULT_MAX_DOCUMENT_BYTES = 2 * 1024 * 1024
DEFAULT_MAX_CHUNK_BYTES = 64 * 1024
AUDIENCES = ("user", "developer")
_EXCLUDED_DIRECTORIES = (
    ".git",
    ".venv",
    "__pycache__",
    "node_modules",
    "target",
    "dist",
    "data",
    "logs",
    "workspace",
)
_EXCLUDED_PREFIXES = (
    "openspec/changes/",
    "openspec/archive/",
    "py/packages/server/src/aodev_server/built_in_documentation/",
)
_MARKDOWN_SUFFIXES = (".md", ".markdown")
_ATX_HEADING = re.compile(r"^(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_SETEXT_UNDERLINE = re.compile(r"^[ \t]*(=+|-+)[ \t]*$")
_FENCE_OPEN = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")


class DocsBuildError(RuntimeError):
    """A documentation source cannot be compiled into a safe artifact."""

    def __init__(self, source: str, message: str) -> None:
        self.source = source
        super().__init__(f"{source}: {message}")


@dataclass(frozen=True, slots=True)
class DocumentSpec:
    path: str
    default_audience: str | None
    section_audiences: tuple[tuple[str, tuple[str, ...]], ...]


@dataclass(frozen=True, slots=True)
class BuildManifest:
    version: int
    max_document_bytes: int
    max_chunk_bytes: int
    documents: tuple[DocumentSpec, ...]


@dataclass(frozen=True, slots=True)
class DocumentationChunk:
    id: str
    document: str
    title: str
    heading: str
    order: int
    audiences: tuple[str, ...]
    text: str
    content_hash: str

    def as_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "document": self.document,
            "title": self.title,
            "heading": self.heading,
            "order": self.order,
            "audiences": list(self.audiences),
            "text": self.text,
            "content_hash": self.content_hash,
        }


@dataclass(frozen=True, slots=True)
class BuildResult:
    entries: tuple[DocumentationChunk, ...]
    manifest: dict[str, Any]
    entries_bytes: bytes
    manifest_bytes: bytes


def _audiences(value: Any, source: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise DocsBuildError(source, "audiences must be a nonempty array")
    if any(not isinstance(item, str) or item not in AUDIENCES for item in value):
        allowed = ", ".join(AUDIENCES)
        raise DocsBuildError(source, f"audiences must contain only: {allowed}")
    return tuple(sorted(set(value)))


def load_manifest(path: Path) -> BuildManifest:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise DocsBuildError(str(path), f"cannot read build manifest: {exc}") from None
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise DocsBuildError(str(path), f"invalid build manifest: {exc}") from None
    if not isinstance(data, dict) or data.get("version") != FORMAT_VERSION:
        raise DocsBuildError(
            str(path), f"unsupported build manifest version: {data.get('version')}"
        )
    max_document_bytes = data.get("max_document_bytes", DEFAULT_MAX_DOCUMENT_BYTES)
    max_chunk_bytes = data.get("max_chunk_bytes", DEFAULT_MAX_CHUNK_BYTES)
    for name, value in (
        ("max_document_bytes", max_document_bytes),
        ("max_chunk_bytes", max_chunk_bytes),
    ):
        if type(value) is not int or value < 1:
            raise DocsBuildError(str(path), f"{name} must be a positive integer")
    raw_documents = data.get("documents")
    if not isinstance(raw_documents, list) or not raw_documents:
        raise DocsBuildError(str(path), "documents must be a nonempty array")
    documents: list[DocumentSpec] = []
    seen: set[str] = set()
    for index, item in enumerate(raw_documents):
        source = f"{path}: documents[{index}]"
        if not isinstance(item, dict):
            raise DocsBuildError(source, "document entry must be a table")
        document_path = item.get("path")
        if not isinstance(document_path, str) or not document_path.strip():
            raise DocsBuildError(source, "path must be a nonempty string")
        document_path = document_path.strip()
        if document_path in seen:
            raise DocsBuildError(source, "document path is selected twice")
        seen.add(document_path)
        default = item.get("default_audience")
        if default is not None:
            if not isinstance(default, str) or default not in AUDIENCES:
                raise DocsBuildError(source, "default_audience must be user or developer")
        raw_sections = item.get("sections", [])
        if not isinstance(raw_sections, list):
            raise DocsBuildError(source, "sections must be an array")
        sections: list[tuple[str, tuple[str, ...]]] = []
        section_headings: set[str] = set()
        for section_index, section in enumerate(raw_sections):
            section_source = f"{source}.sections[{section_index}]"
            if not isinstance(section, dict):
                raise DocsBuildError(section_source, "section override must be a table")
            heading = section.get("heading")
            if not isinstance(heading, str) or not heading.strip():
                raise DocsBuildError(section_source, "heading must be a nonempty string")
            heading = heading.strip()
            if heading in section_headings:
                raise DocsBuildError(section_source, "heading override is declared twice")
            section_headings.add(heading)
            sections.append((heading, _audiences(section.get("audiences"), section_source)))
        documents.append(DocumentSpec(document_path, default, tuple(sections)))
    return BuildManifest(
        version=FORMAT_VERSION,
        max_document_bytes=max_document_bytes,
        max_chunk_bytes=max_chunk_bytes,
        documents=tuple(documents),
    )


def _is_excluded(relative: str) -> bool:
    parts = relative.split("/")
    if any(part in _EXCLUDED_DIRECTORIES for part in parts):
        return True
    return any(relative.startswith(prefix) for prefix in _EXCLUDED_PREFIXES)


def _is_markdown(path: Path) -> bool:
    return path.suffix.lower() in _MARKDOWN_SUFFIXES


def _select_documents(root: Path, spec: DocumentSpec) -> list[Path]:
    pattern = spec.path
    has_magic = any(char in pattern for char in "*?[")
    if has_magic:
        if pattern.endswith("/**"):
            matches = sorted((root / pattern[:-3]).rglob("*"))
        else:
            matches = sorted(root.glob(pattern))
    else:
        candidate = root / pattern
        if not candidate.exists():
            raise DocsBuildError(pattern, "selected source does not exist")
        matches = [candidate]
    selected: list[Path] = []
    for match in matches:
        if not match.is_file() or not _is_markdown(match):
            continue
        try:
            relative = match.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            raise DocsBuildError(pattern, "selected path escapes the repository") from None
        if _is_excluded(relative):
            continue
        selected.append(match)
    return sorted(set(selected), key=lambda item: item.as_posix())


def _fence_marker(line: str) -> tuple[str, int] | None:
    match = _FENCE_OPEN.match(line)
    if match is None:
        return None
    marker = match.group(1)
    return marker[0], len(marker)


def _split_sections(
    text: str,
) -> tuple[str, list[str], list[tuple[tuple[int, str], list[str]]]]:
    """Return the document title, preamble lines, and heading sections.

    Each section owns its heading line and all following lines up to the next
    heading outside a fenced code block. A chunk never splits a fenced block.
    """

    lines = text.splitlines()
    sections: list[tuple[tuple[int, str], list[str]]] = []
    preamble: list[str] = []
    fence: tuple[str, int] | None = None
    current: tuple[int, str] | None = None
    current_lines: list[str] = []
    first_h1: str | None = None
    first_heading: str | None = None

    def flush() -> None:
        nonlocal current, current_lines
        if current is not None:
            sections.append((current, current_lines))
        current = None
        current_lines = []

    index = 0
    while index < len(lines):
        line = lines[index]
        if fence is not None:
            target = current_lines if current is not None else preamble
            target.append(line)
            closing = _fence_marker(line)
            if closing is not None and closing[0] == fence[0] and closing[1] >= fence[1]:
                fence = None
            index += 1
            continue
        opening = _fence_marker(line)
        if opening is not None:
            fence = opening
            (current_lines if current is not None else preamble).append(line)
            index += 1
            continue
        heading: tuple[int, str] | None = None
        consumed = 1
        match = _ATX_HEADING.match(line)
        if match is not None:
            heading = (len(match.group(1)), match.group(2).strip())
        elif (
            index + 1 < len(lines)
            and line.strip()
            and (underline := _SETEXT_UNDERLINE.match(lines[index + 1])) is not None
        ):
            level = 1 if underline.group(1).startswith("=") else 2
            heading = (level, line.strip())
            consumed = 2
        if heading is not None:
            flush()
            current = heading
            # Preserve the original heading line(s) as section text.
            current_lines = list(lines[index : index + consumed])
            if heading[0] == 1 and first_h1 is None:
                first_h1 = heading[1]
            if first_heading is None:
                first_heading = heading[1]
            index += consumed
            continue
        (current_lines if current is not None else preamble).append(line)
        index += 1
    flush()
    title = first_h1 or first_heading
    return title or "", preamble, sections


def _resolve_audiences(
    spec: DocumentSpec, stack: list[tuple[int, str]], source: str
) -> tuple[str, ...]:
    overrides = dict(spec.section_audiences)
    # The deepest matching heading override wins for it and its descendants.
    for _, heading in reversed(stack):
        if heading in overrides:
            return overrides[heading]
    if spec.default_audience is None:
        raise DocsBuildError(source, "document or heading is not classified into an audience")
    return (spec.default_audience,)


def _chunk_id(document: str, heading_path: str, occurrence: int) -> str:
    digest = hashlib.sha256(f"{document}\0{heading_path}\0{occurrence}".encode()).hexdigest()
    return f"doc_{digest[:24]}"


def _chunk_document(
    root: Path, spec: DocumentSpec, path: Path, max_document_bytes: int, max_chunk_bytes: int
) -> list[DocumentationChunk]:
    relative = path.resolve().relative_to(root.resolve()).as_posix()
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise DocsBuildError(relative, f"cannot read source: {exc}") from None
    if len(raw) > max_document_bytes:
        raise DocsBuildError(relative, "document exceeds the configured size limit")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise DocsBuildError(relative, "document is not valid UTF-8") from None
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        return []
    title, preamble, sections = _split_sections(text)
    title = title or Path(relative).stem
    if not sections:
        heading = title
        body = text.strip("\n")
        audiences = _resolve_audiences(spec, [], relative)
        return [_make_chunk(relative, title, heading, 0, 0, audiences, body, max_chunk_bytes)]

    chunks: list[DocumentationChunk] = []
    stack: list[tuple[int, str]] = []
    occurrences: dict[str, int] = {}
    # Text before the first heading is attached to a title chunk when present.
    if any(line.strip() for line in preamble):
        heading = title
        occurrence = occurrences.get(heading, 0)
        occurrences[heading] = occurrence + 1
        body = "\n".join(preamble).strip("\n")
        audiences = _resolve_audiences(spec, [], relative)
        chunks.append(
            _make_chunk(
                relative,
                title,
                heading,
                len(chunks),
                occurrence,
                audiences,
                body,
                max_chunk_bytes,
            )
        )
    for (level, heading), lines in sections:
        while stack and stack[-1][0] >= level:
            stack.pop()
        stack.append((level, heading))
        heading_path = " > ".join(item[1] for item in stack)
        occurrence = occurrences.get(heading_path, 0)
        occurrences[heading_path] = occurrence + 1
        body = "\n".join(lines).strip("\n")
        audiences = _resolve_audiences(spec, stack, relative)
        chunks.append(
            _make_chunk(
                relative,
                title,
                heading_path,
                len(chunks),
                occurrence,
                audiences,
                body,
                max_chunk_bytes,
            )
        )
    return chunks


def _make_chunk(
    document: str,
    title: str,
    heading: str,
    order: int,
    occurrence: int,
    audiences: tuple[str, ...],
    text: str,
    max_chunk_bytes: int,
) -> DocumentationChunk:
    encoded = text.encode("utf-8")
    if len(encoded) > max_chunk_bytes:
        raise DocsBuildError(
            document, f"chunk at heading {heading!r} exceeds the configured size limit"
        )
    _reject_secrets(document, heading, text)
    return DocumentationChunk(
        id=_chunk_id(document, heading, occurrence),
        document=document,
        title=title,
        heading=heading,
        order=order,
        audiences=audiences,
        text=text,
        content_hash=hashlib.sha256(encoded).hexdigest(),
    )


def _reject_secrets(document: str, heading: str, text: str) -> None:
    from aodev_core.memory_redaction import redact_memory_text

    try:
        _, kinds = redact_memory_text(text)
    except Exception:
        raise DocsBuildError(document, f"secret detection failed at heading {heading!r}") from None
    if kinds:
        # Never include the matched value. Kinds are safe, fixed identifiers.
        raise DocsBuildError(
            document,
            f"recognized secrets ({', '.join(kinds)}) at heading {heading!r}",
        )


def _git_value(root: Path, *arguments: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *arguments],
            capture_output=True,
            text=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    value = result.stdout.strip()
    return value or None


def _source_metadata(root: Path) -> tuple[str, str]:
    revision = os.environ.get("AODEV_DOCS_SOURCE_REVISION") or _git_value(root, "rev-parse", "HEAD")
    timestamp = os.environ.get("AODEV_DOCS_SOURCE_TIMESTAMP") or _git_value(
        root, "show", "-s", "--format=%cI", "HEAD"
    )
    return revision or "unknown", timestamp or "1970-01-01T00:00:00Z"


def build_artifact(root: Path, manifest_path: Path) -> BuildResult:
    manifest = load_manifest(manifest_path)
    chunks: list[DocumentationChunk] = []
    covered: set[str] = set()
    for spec in manifest.documents:
        for path in _select_documents(root, spec):
            relative = path.resolve().relative_to(root.resolve()).as_posix()
            if relative in covered:
                raise DocsBuildError(relative, "document is selected by more than one entry")
            covered.add(relative)
            chunks.extend(
                _chunk_document(
                    root, spec, path, manifest.max_document_bytes, manifest.max_chunk_bytes
                )
            )
    lines = [
        json.dumps(chunk.as_json(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
        for chunk in chunks
    ]
    entries_bytes = "".join(lines).encode("utf-8")
    content_hash = hashlib.sha256(entries_bytes).hexdigest()
    counts = {
        audience: sum(1 for chunk in chunks if audience in chunk.audiences)
        for audience in AUDIENCES
    }
    revision, timestamp = _source_metadata(root)
    artifact_manifest = {
        "format_version": FORMAT_VERSION,
        "source_revision": revision,
        "source_timestamp": timestamp,
        "content_hash": content_hash,
        "chunk_count": len(chunks),
        "chunk_counts": counts,
        "document_count": len({chunk.document for chunk in chunks}),
    }
    manifest_bytes = (
        json.dumps(artifact_manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    ).encode("utf-8")
    return BuildResult(
        entries=tuple(chunks),
        manifest=artifact_manifest,
        entries_bytes=entries_bytes,
        manifest_bytes=manifest_bytes,
    )


def write_artifact(result: BuildResult, output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "entries.jsonl").write_bytes(result.entries_bytes)
    (output_dir / "manifest.json").write_bytes(result.manifest_bytes)


def artifact_is_current(result: BuildResult, output_dir: Path) -> bool:
    entries = output_dir / "entries.jsonl"
    manifest = output_dir / "manifest.json"
    try:
        return (
            entries.read_bytes() == result.entries_bytes
            and manifest.read_bytes() == result.manifest_bytes
        )
    except OSError:
        return False


def _default_paths() -> tuple[Path, Path]:
    root = Path(__file__).resolve().parents[3]
    return root, root / DEFAULT_MANIFEST


def cmd_docs_build(args: Any) -> int:
    root, default_manifest = _default_paths()
    manifest_path = Path(args.manifest) if args.manifest else default_manifest
    output_dir = Path(args.output) if args.output else root / DEFAULT_OUTPUT
    try:
        result = build_artifact(root, manifest_path)
    except DocsBuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    write_artifact(result, output_dir)
    counts = ", ".join(f"{name}={count}" for name, count in result.manifest["chunk_counts"].items())
    print(
        f"Generated {result.manifest['chunk_count']} documentation chunks "
        f"from {result.manifest['document_count']} documents ({counts}) "
        f"in {output_dir}"
    )
    return 0


def cmd_docs_check(args: Any) -> int:
    root, default_manifest = _default_paths()
    manifest_path = Path(args.manifest) if args.manifest else default_manifest
    output_dir = Path(args.output) if args.output else root / DEFAULT_OUTPUT
    try:
        result = build_artifact(root, manifest_path)
    except DocsBuildError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    if not artifact_is_current(result, output_dir):
        print(
            "ERROR: documentation artifact is stale or missing; "
            "run `just docs-memory` (or `aodev-devtools docs build`)",
            file=sys.stderr,
        )
        return 1
    print("documentation artifact: OK")
    return 0


def add_docs_subparsers(subparsers: Any) -> None:
    parser = subparsers.add_parser("docs", help="Compile built-in documentation memory")
    docs_sub = parser.add_subparsers(dest="docs_subcommand")
    build_parser = docs_sub.add_parser("build", help="Compile the documentation artifact")
    build_parser.add_argument("--manifest", help="Build manifest path")
    build_parser.add_argument("--output", help="Artifact output directory")
    build_parser.set_defaults(func=cmd_docs_build)
    check_parser = docs_sub.add_parser(
        "check", help="Fail when the documentation artifact is stale"
    )
    check_parser.add_argument("--manifest", help="Build manifest path")
    check_parser.add_argument("--output", help="Artifact output directory")
    check_parser.set_defaults(func=cmd_docs_check)
