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

    for command in ("up", "dev"):
        launcher = sub.add_parser(command, help=f"Launch the application ({command})")
        launcher.add_argument("--no-open", action="store_true")
        launcher.add_argument("--port", type=int)
        launcher.add_argument("--config", action="append", default=[])
        launcher.add_argument("--db")
        if command == "up":
            launcher.add_argument("--rebuild", action="store_true")

    from aodev_devtools.apple_fm import add_apple_fm_subparsers

    add_apple_fm_subparsers(sub)

    args = parser.parse_args(argv)
    if args.command in ("up", "dev"):
        return launch(args, ROOT, forwarded)
    if forwarded:
        parser.error("arguments after -- are only supported by up and dev")
    if not getattr(args, "func", None):
        parser.print_help()
        return 1
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
