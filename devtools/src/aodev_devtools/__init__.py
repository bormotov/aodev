"""aodev-devtools: development tooling for the aodev project."""

from __future__ import annotations

import argparse
import ast
import io
import json
import pathlib
import subprocess
import sys
import tokenize

import jsonschema
import yaml
from openapi_spec_validator import validate_spec
from referencing import Registry, Resource

ROOT = pathlib.Path(__file__).resolve().parents[3]
API_DIR = ROOT / "api"
OPENAPI_PATH = API_DIR / "openapi.yaml"
SCHEMAS_DIR = API_DIR / "schemas"
EXAMPLES_DIR = API_DIR / "examples"
CONFORMANCE_DIR = ROOT / "api" / "conformance"
SYSTEM_DESCRIPTION_PATH = (
    ROOT / "py" / "packages" / "server" / "src" / "aodev_server" / "system_description.json"
)
MODEL_FLAGS = [
    "datamodel-codegen",
    "--output-model-type",
    "pydantic_v2.BaseModel",
    "--field-constraints",
    "--use-standard-collections",
    "--use-union-operator",
    "--disable-timestamp",
    "--no-formatters",
]


def _generate_model(schema_path: pathlib.Path, output_path: pathlib.Path) -> None:
    """Generate and format a model identically for generation and drift checks."""
    subprocess.run(
        [*MODEL_FLAGS, "--input", str(schema_path), "--output", str(output_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    source = output_path.read_text(encoding="utf-8")
    lines = source.splitlines(keepends=True)
    # Ruff does not wrap long string literals. Split them into adjacent literals,
    # preserving the exact schema description while making each line formattable.
    tokens = tokenize.generate_tokens(io.StringIO(source).readline)
    replacements = []
    for token in tokens:
        if (
            token.type != tokenize.STRING
            or token.start[0] != token.end[0]
            or len(lines[token.start[0] - 1].rstrip("\n")) <= 100
        ):
            continue
        value = ast.literal_eval(token.string)
        if isinstance(value, str) and len(value) > 32:
            chunks = [repr(value[i : i + 32]) for i in range(0, len(value), 32)]
            replacements.append((token.start, token.end, "(\n" + "\n".join(chunks) + "\n)"))
    for start, end, replacement in reversed(replacements):
        line = lines[start[0] - 1]
        lines[start[0] - 1] = line[: start[1]] + replacement + line[end[1] :]
    if replacements:
        output_path.write_text("".join(lines), encoding="utf-8")
    subprocess.run(
        [
            "ruff",
            "check",
            "--select",
            "I",
            "--fix",
            "--config",
            str(ROOT / "pyproject.toml"),
            str(output_path),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    subprocess.run(
        ["ruff", "format", "--config", str(ROOT / "pyproject.toml"), str(output_path)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )


def _load_yaml(path: pathlib.Path):
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def _load_json(path: pathlib.Path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _spec_operation_ids(spec: dict) -> set[str]:
    ids: set[str] = set()
    for path_item in spec.get("paths", {}).values():
        if not isinstance(path_item, dict):
            continue
        for method, op in path_item.items():
            if method in {
                "get",
                "post",
                "put",
                "patch",
                "delete",
                "head",
                "options",
                "trace",
            }:
                if isinstance(op, dict) and "operationId" in op:
                    ids.add(op["operationId"])
    return ids


def _conformance_operation_ids() -> set[str]:
    """Find operationId strings referenced by conformance test code."""
    found: set[str] = set()
    conformance_test_dir = CONFORMANCE_DIR / "tests"
    if not conformance_test_dir.is_dir():
        return found
    import re

    # Match camelCase identifiers (contain at least one uppercase letter)
    # that could be operationIds, e.g. getInfo, listBackends, createTurn.
    op_id_re = re.compile(r"['\"]([a-z][a-z0-9]*[A-Z][a-zA-Z0-9]*)['\"]")
    for test_file in sorted(conformance_test_dir.glob("test_*.py")):
        text = test_file.read_text(encoding="utf-8")
        for match in op_id_re.finditer(text):
            found.add(match.group(1))
    return found


def _json_type(value) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    return "value"


def _schema_type(prop: dict) -> str:
    value_type = prop.get("type")
    if isinstance(value_type, list):
        return " | ".join(str(item) for item in value_type)
    if isinstance(value_type, str):
        return value_type
    reference = prop.get("$ref")
    if isinstance(reference, str):
        return reference.rsplit("/", 1)[-1]
    return "value"


def _entity_fields(path: pathlib.Path) -> tuple[list[dict], str]:
    schema = _load_json(path)
    required = set(schema.get("required", ()))
    fields = [
        {
            "name": name,
            "type": _schema_type(prop),
            "required": name in required,
            "description": prop.get("description", ""),
        }
        for name, prop in schema.get("properties", {}).items()
    ]
    return fields, schema.get("description", "")


def _configured_editors() -> dict[str, str | None]:
    """Read the WebUI's real per-setting editor support and kind."""
    source = ROOT / "web" / "src" / "features" / "system" / "ConfigurationSection.tsx"
    import re

    text = source.read_text(encoding="utf-8")
    editors: dict[str, str | None] = {}
    for match in re.finditer(r'"([a-z_.]+)":\s*\{(.*?)\}', text, flags=re.DOTALL):
        kind = re.search(r'kind:\s*"([a-z]+)"', match.group(2))
        editors[match.group(1)] = kind.group(1) if kind else None
    return editors


_EDITOR_TYPES = {"text": "string", "number": "number", "boolean": "boolean"}


def _description_document() -> dict:
    """Build the installed system description from shipped schemas and options."""
    from pathlib import Path

    from aodev_server.config_validation import (
        supported_backend_kinds,
        supported_option_paths,
    )
    from aodev_server.managed_config import _defaults, config_options

    from aodev_devtools.system_catalog import AREAS, entry_policies, load_policy

    policy = load_policy()
    field_policies = entry_policies("field", policy)
    option_policies = entry_policies("option", policy)
    entity_files = {
        "agent": "agent.json",
        "session": "session.json",
        "project": "project.json",
        "skill": "skill.json",
        "integration": "integration.json",
        "backend": "backend.json",
        "role": "role.json",
    }
    entity_relationships = {
        "agent": [
            "A Session references one durable Agent and resolves its current settings each turn.",
            "An Agent belongs to an optional workspace; global Agents are eligible everywhere.",
            "An Agent selects one backend and an optional model; null selects that backend's "
            "default.",
            "The Agent form sets the backend and optional model.",
            "An Agent attaches ordered Skills and integrations.",
        ],
        "session": [
            "A Session references one Agent and may belong to one workspace-owned project.",
            "A Session's project determines its workspace and project Skill context.",
        ],
        "project": [
            "A Project belongs to one workspace and has a workspace-relative optional directory.",
            "Sessions may reference a Project; the project supplies the workspace.",
            "Projects management sets project fields.",
        ],
        "skill": [
            "A Skill is global, workspace-scoped, project-scoped, or built-in.",
            "Agents attach Skills by managed ID or qualified reference.",
        ],
        "integration": [
            "An Integration provides external tools to Agents that select it.",
            "Integration credentials are write-only and never appear in reads.",
        ],
        "backend": [
            "A Backend is a named inference resource referenced by Agents.",
            "A Backend may expose a live model catalog and a configured default model.",
            "System's Backends tab exposes managed backend options.",
        ],
        "role": [
            "Role overrides apply between the release defaults and agent pins.",
            "Role assignments returned to an agent are limited to its inspection scope.",
        ],
    }
    entity_ui = {
        "agent": {"page": "Agents", "route": "#/agents", "editor": "Agent form"},
        "session": {"page": "Chat", "route": "#/sessions/<session_id>", "editor": "Chat"},
        "project": {"page": "Projects", "route": "#/projects", "editor": "Project form"},
        "skill": {"page": "Skills", "route": "#/skills", "editor": "Skill editor"},
        "integration": {
            "page": "Integrations",
            "route": "#/integrations",
            "editor": "Integration settings",
        },
        "backend": {
            "page": "System",
            "section": "backends",
            "route": "#/system#backends",
            "editor": "Backend settings",
        },
        "role": {"page": "Roles", "route": "#/roles", "editor": "Role editor"},
    }
    entities: dict[str, dict] = {}
    for name, filename in entity_files.items():
        fields, description = _entity_fields(SCHEMAS_DIR / filename)
        entities[name] = {
            "description": description or f"{name.capitalize()} resource.",
            "fields": [
                {**field, **classification}
                for field in fields
                if (
                    classification := field_policies.get(
                        f"{filename.removesuffix('.json')}.{field['name']}"
                    )
                )
            ],
            "relationships": entity_relationships[name],
            "ui": entity_ui[name],
        }
    info = _load_json(SCHEMAS_DIR / "info.json")
    capabilities = info["properties"]["capabilities"]["items"].get("enum", [])
    entities["capability"] = {
        "description": "Server capability identifiers advertised by Info.",
        "fields": [
            {
                "name": "id",
                "type": "string",
                "required": True,
                "description": "Capability identifier.",
            }
        ],
        "relationships": [
            "A capability describes optional behavior this server supports.",
            "An Agent's selections are separate from advertised capabilities.",
        ],
        "ui": {
            "page": "System",
            "section": "system",
            "route": "#/system#system",
            "editor": "System overview",
        },
        "values": capabilities,
    }

    defaults = _defaults(Path("/data"))
    default_values = dict(config_options(defaults))
    editor_kinds = _configured_editors()
    sections = {
        "server": ("System", "server", "#/system#server"),
        "workspace": ("System", "workspace", "#/system#workspace"),
        "storage": ("System", "storage", "#/system#storage"),
        "logging": ("System", "logging", "#/system#logging"),
        "repetition_detection": (
            "System",
            "repetition_detection",
            "#/system#repetition_detection",
        ),
        "disk_skills": ("System", "disk_skills", "#/system#disk_skills"),
        "memory": ("System", "memory", "#/system#memory"),
    }
    settings: list[dict] = []
    for path in supported_option_paths({"backends": []}):
        section = path[0]
        dotted = ".".join(path)
        page, tab, route = sections.get(section, ("System", section, f"#/system#{section}"))
        kind = editor_kinds.get(dotted)
        settings.append(
            {
                "path": list(path),
                "type": _EDITOR_TYPES.get(kind or "", _json_type(default_values.get(path))),
                "default": default_values.get(path)
                if type(default_values.get(path)) in (bool, int, float)
                or path == ("server", "web_palette")
                else None,
                "policy": option_policies.get(dotted, {}),
                "ui": {
                    "page": page,
                    "section": tab,
                    "route": route,
                    "editable": dotted in editor_kinds,
                    "restart_required": True,
                },
            }
        )
    backend_settings: list[dict] = []
    for kind in supported_backend_kinds():
        for path in supported_option_paths({"backends": [{"id": kind, "kind": kind}]}):
            if path[:2] != ("backends", kind):
                continue
            name = path[2]
            sample = next(
                (
                    value
                    for entry in defaults.get("backends", ())
                    if entry.get("kind") == kind
                    for option_name, value in entry.items()
                    if option_name == name
                ),
                None,
            )
            backend_settings.append(
                {
                    "kind": kind,
                    "name": name,
                    "policy": option_policies.get(f"backends.{kind}.{name}", {}),
                    "type": _EDITOR_TYPES.get(
                        editor_kinds.get(f"backends.{name}") or "",
                        _json_type(sample),
                    ),
                    "ui": {
                        "page": "System",
                        "section": "backends",
                        "route": "#/system#backends",
                        "editable": f"backends.{name}" in editor_kinds,
                        "restart_required": True,
                    },
                }
            )
    return {
        "version": 1,
        "entities": entities,
        "settings": settings,
        "backend_settings": backend_settings,
        "areas": {
            name: {"description": description, "inspection": inspection, "proposal": proposal}
            for name, (description, inspection, proposal) in AREAS.items()
        },
    }


def _system_description_text() -> str:
    return json.dumps(_description_document(), indent=2, ensure_ascii=False) + "\n"


def cmd_api_gen_system_info(args: argparse.Namespace) -> int:
    SYSTEM_DESCRIPTION_PATH.write_text(_system_description_text(), encoding="utf-8")
    print(f"Generated {SYSTEM_DESCRIPTION_PATH}")
    return 0


def cmd_api_lint(args: argparse.Namespace) -> int:
    errors: list[str] = []

    # 1. Validate openapi.yaml is OpenAPI 3.1 and every $ref resolves.
    try:
        spec = _load_yaml(OPENAPI_PATH)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: cannot load openapi.yaml: {exc}")
        return 1

    if spec.get("openapi") != "3.1.0":
        errors.append(f"openapi.yaml: openapi version is {spec.get('openapi')!r}, expected 3.1.0")

    try:
        validate_spec(spec)
    except Exception as exc:  # noqa: BLE001
        errors.append(f"openapi.yaml: spec validation failed: {exc}")

    spec_ids = _spec_operation_ids(spec)

    # 2. Every example validates against its schema.
    if EXAMPLES_DIR.is_dir():
        registry = Registry().with_resources(
            (schema["$id"], Resource.from_contents(schema))
            for schema in map(_load_json, SCHEMAS_DIR.glob("*.json"))
        )
        for example_path in sorted(EXAMPLES_DIR.glob("*.example.json")):
            schema_name = example_path.name.removesuffix(".example.json") + ".json"
            schema_path = SCHEMAS_DIR / schema_name
            if not schema_path.exists():
                errors.append(f"example {example_path.name}: no matching schema {schema_name}")
                continue
            try:
                example = _load_json(example_path)
                schema = _load_json(schema_path)
                jsonschema.validate(example, schema, registry=registry)
            except Exception as exc:  # noqa: BLE001
                errors.append(f"example {example_path.name}: {exc}")

    # 3. Every operationId referenced by conformance tests exists in the spec.
    conformance_ids = _conformance_operation_ids()
    missing = conformance_ids - spec_ids
    if missing:
        errors.append(f"conformance tests reference unknown operationIds: {sorted(missing)}")

    # 4. Committed DTO models must match a fresh generation from api/schemas/.
    errors.extend(_dto_staleness_errors())

    # 5. The installed system description must match shipped schemas and options.
    from aodev_server.config_validation import supported_option_paths

    from aodev_devtools.system_catalog import (
        _system_tool_specs,
        inventory,
        load_policy,
        validate_policy,
        validate_tool_surface,
    )

    errors.extend(validate_policy(inventory(spec, SCHEMAS_DIR, ROOT), load_policy()))
    errors.extend(
        validate_tool_surface(
            _system_tool_specs(),
            _description_document(),
            {path[0] for path in supported_option_paths({"backends": []})},
        )
    )
    if not SYSTEM_DESCRIPTION_PATH.exists():
        errors.append(f"system description missing: {SYSTEM_DESCRIPTION_PATH}")
    elif SYSTEM_DESCRIPTION_PATH.read_text(encoding="utf-8") != _system_description_text():
        errors.append("system description stale: run aodev-devtools api gen-system-info")

    if errors:
        for err in errors:
            print(f"ERROR: {err}")
        return 1

    print("api lint: OK")
    return 0


def _dto_staleness_errors() -> list[str]:
    import filecmp
    import tempfile

    errors: list[str] = []
    models_dir = ROOT / "py" / "packages" / "server" / "src" / "aodev_server" / "api" / "models"

    if not models_dir.is_dir():
        return [f"committed models directory missing: {models_dir}"]

    schema_files = sorted(SCHEMAS_DIR.glob("*.json"))
    if not schema_files:
        return []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = pathlib.Path(tmp)
        for schema_path in schema_files:
            output_path = tmp_path / f"{schema_path.stem}.py"
            try:
                _generate_model(schema_path, output_path)
            except subprocess.CalledProcessError as exc:
                errors.append(
                    f"model generation failed for {schema_path.name}: {exc.stderr.strip()}"
                )
                continue
            committed = models_dir / f"{schema_path.stem}.py"
            if not committed.exists():
                errors.append(f"committed model missing: {committed}")
            elif not filecmp.cmp(output_path, committed, shallow=False):
                errors.append(
                    f"committed model stale: {committed.name} (run aodev-devtools api gen-models)"
                )

    return errors


def cmd_api_gen_models(args: argparse.Namespace) -> int:
    models_dir = ROOT / "py" / "packages" / "server" / "src" / "aodev_server" / "api" / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    schema_files = sorted(SCHEMAS_DIR.glob("*.json"))
    if not schema_files:
        print("ERROR: no schema files found in api/schemas/")
        return 1

    for schema_path in schema_files:
        output_path = models_dir / f"{schema_path.stem}.py"
        try:
            _generate_model(schema_path, output_path)
        except subprocess.CalledProcessError as exc:
            print(f"ERROR: model generation failed for {schema_path.name}:")
            print(exc.stderr)
            return 1

    print(f"Generated {len(schema_files)} models into {models_dir}")
    return 0


def cmd_version_check(args: argparse.Namespace) -> int:
    from aodev_devtools.versioning import version_errors

    errors = version_errors(ROOT)
    if errors:
        for error in errors:
            print(f"ERROR: {error}")
        return 1
    print(f"version check: OK ({(ROOT / 'VERSION').read_text(encoding='utf-8').strip()})")
    return 0


def cmd_version_archive(args: argparse.Namespace) -> int:
    from aodev_devtools.versioning import archive_change

    try:
        receipt, created = archive_change(ROOT, args.change, args.level, args.rationale)
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1
    if not created:
        print(
            f"Already archived: {receipt['change']} "
            f"({receipt['from']} -> {receipt['to']}, {receipt['level']})"
        )
        print(f"Archived to: {receipt['archive_path']}")
        return 0
    print("Archive Complete")
    print(f"Change: {receipt['change']}")
    print(f"Archived to: {receipt['archive_path']}")
    print(f"Version: {receipt['from']} -> {receipt['to']} ({receipt['level']})")
    print(f"Rationale: {receipt['rationale']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    from aodev_devtools.launcher import launch

    argv = list(sys.argv[1:] if argv is None else argv)
    forwarded: list[str] = []
    if "--" in argv:
        index = argv.index("--")
        forwarded, argv = argv[index + 1 :], argv[:index]
    parser = argparse.ArgumentParser(prog="aodev-devtools")
    sub = parser.add_subparsers(dest="command")

    api_parser = sub.add_parser("api", help="API contract tooling")
    api_sub = api_parser.add_subparsers(dest="subcommand")
    lint_parser = api_sub.add_parser("lint", help="Lint the API contract")
    lint_parser.set_defaults(func=cmd_api_lint)
    gen_parser = api_sub.add_parser("gen-models", help="Generate pydantic DTOs from api/schemas/")
    gen_parser.set_defaults(func=cmd_api_gen_models)
    system_parser = api_sub.add_parser(
        "gen-system-info", help="Generate the installed system description"
    )
    system_parser.set_defaults(func=cmd_api_gen_system_info)

    version_parser = sub.add_parser("version", help="Product version tooling")
    version_sub = version_parser.add_subparsers(dest="version_subcommand")
    version_check_parser = version_sub.add_parser(
        "check", help="Check SemVer and component version consistency"
    )
    version_check_parser.set_defaults(func=cmd_version_check)
    version_archive_parser = version_sub.add_parser(
        "archive", help="Archive an OpenSpec change and increment the product version"
    )
    version_archive_parser.add_argument("change", help="Active OpenSpec change name")
    version_archive_parser.add_argument(
        "--level", choices=("major", "minor", "patch"), required=True
    )
    version_archive_parser.add_argument("--rationale", required=True)
    version_archive_parser.set_defaults(func=cmd_version_archive)

    release_parser = sub.add_parser("release-wheel", help="Build the single release wheel")
    release_parser.add_argument("--output", type=pathlib.Path)
    release_parser.set_defaults(func=cmd_release_wheel)

    for command in ("up", "dev"):
        launcher = sub.add_parser(command, help=f"Launch the application ({command})")
        launcher.add_argument("--no-open", action="store_true")
        launcher.add_argument("--port", type=int)
        launcher.add_argument("--config", action="append", default=[])
        launcher.add_argument("--db")
        if command == "up":
            launcher.add_argument("--rebuild", action="store_true")
            launcher.add_argument("--ui-build-done", action="store_true", help=argparse.SUPPRESS)

    from aodev_devtools.apple_fm import add_apple_fm_subparsers

    add_apple_fm_subparsers(sub)

    from aodev_devtools.docs_memory import add_docs_subparsers

    add_docs_subparsers(sub)

    args = parser.parse_args(argv)
    if args.command in ("up", "dev"):
        return launch(args, ROOT, forwarded)
    if forwarded:
        parser.error("arguments after -- are only supported by up and dev")
    if not getattr(args, "func", None):
        parser.print_help()
        return 1
    return args.func(args)


def cmd_release_wheel(args: argparse.Namespace) -> int:
    from aodev_devtools.release_wheel import build

    output = args.output or ROOT / "dist"
    print(build(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
