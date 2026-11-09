#!/usr/bin/env bash
# Bootstrap the monorepo skeleton: root uv workspace (Python) + root cargo workspace (Rust).
# Run from the repository root. Idempotent: existing files are never overwritten.
#
# Usage: scripts/bootstrap.sh [--prefix oa] [--no-rust]
#   --prefix NAME   package name prefix: NAME-core, NAME-server, ... (default: oa)
#   --no-rust       skip the Rust workspace (it can be added later by re-running without the flag)
#
# Requires: uv. Optional: git, cargo.
set -euo pipefail

PREFIX="oa"
WITH_RUST=1
while [ $# -gt 0 ]; do
  case "$1" in
    --prefix) PREFIX="${2:?--prefix needs a value}"; shift 2 ;;
    --no-rust) WITH_RUST=0; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

[[ "$PREFIX" =~ ^[a-z][a-z0-9]*$ ]] || { echo "invalid --prefix: use lowercase letters/digits" >&2; exit 2; }
command -v uv >/dev/null || { echo "uv is required: https://docs.astral.sh/uv/" >&2; exit 1; }

# write <path> < content   (skips existing files)
write() {
  local path="$1"
  if [ -e "$path" ]; then
    echo "skip    $path (exists)"
    cat >/dev/null
    return 0
  fi
  mkdir -p "$(dirname "$path")"
  cat >"$path"
  echo "create  $path"
}

if [ ! -d .git ] && command -v git >/dev/null; then
  git init -q
  echo "git init"
fi

# ---------------------------------------------------------------- shared files
write .gitignore <<'EOF'
.venv/
__pycache__/
*.pyc
.ruff_cache/
.pytest_cache/
target/
node_modules/
.env
.DS_Store
EOF

write README.md <<EOF
# ${PREFIX}

Agent platform exposed as an HTTP API. See AGENTS.md for layout, rules and commands.
EOF

mkdir -p docs scripts web api/schemas
write web/README.md <<'EOF'
# web

WebUI. Depends only on ../api/openapi.yaml. Not initialised yet.
EOF
write api/openapi.yaml <<EOF
openapi: 3.1.0
info:
  title: ${PREFIX} API
  version: 0.0.0
paths: {}
EOF
touch docs/.gitkeep api/schemas/.gitkeep

# ---------------------------------------------------------------- python / uv
[ -f .python-version ] || uv python pin 3.12

mkdir -p py/packages
for n in core inference store server; do
  [ -f "py/packages/$n/pyproject.toml" ] || \
    uv init --lib "py/packages/$n" --name "${PREFIX}-$n" --vcs none --no-readme --no-pin-python
done
[ -f tools/pyproject.toml ] || \
  uv init --package tools --name "${PREFIX}-tools" --vcs none --no-readme --no-pin-python
[ -f api/conformance/pyproject.toml ] || \
  uv init --bare api/conformance --name "${PREFIX}-conformance" --vcs none --no-pin-python

py_members="core inference store server tools conformance"
root_members="core inference store server tools"   # conformance stays out of the root env on purpose
deps=$(for n in $root_members; do printf '    "%s-%s",\n' "$PREFIX" "$n"; done)
srcs=$(for n in $root_members; do printf '%s-%s = { workspace = true }\n' "$PREFIX" "$n"; done)

write pyproject.toml <<EOF
[project]
name = "${PREFIX}-workspace"
version = "0.0.0"
description = "Workspace root: one dev environment for all Python members"
requires-python = ">=3.12"
dependencies = [
${deps}
]

[dependency-groups]
dev = ["pytest>=8", "pytest-asyncio>=0.24", "ruff>=0.8", "httpx>=0.27"]

[tool.uv]
package = false

[tool.uv.workspace]
members = ["py/packages/*", "tools", "api/conformance"]

[tool.uv.sources]
${srcs}

[tool.pytest.ini_options]
testpaths = ["py", "tools"]
asyncio_mode = "auto"

[tool.ruff]
line-length = 100
extend-exclude = ["rs", "web"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "ASYNC"]
EOF

# Dependency direction: server -> core, inference, store; inference/store -> core.
uv add --package "${PREFIX}-inference" --no-sync "${PREFIX}-core" >/dev/null
uv add --package "${PREFIX}-store"     --no-sync "${PREFIX}-core" >/dev/null
uv add --package "${PREFIX}-server"    --no-sync "${PREFIX}-core" "${PREFIX}-inference" "${PREFIX}-store" >/dev/null
# Conformance is black-box: HTTP client and test runner only, no ${PREFIX}-* dependencies.
uv add --package "${PREFIX}-conformance" --no-sync httpx pytest >/dev/null

write api/conformance/tests/conftest.py <<'EOF'
import os

import pytest


@pytest.fixture(scope="session")
def base_url() -> str:
    url = os.environ.get("CONFORMANCE_BASE_URL")
    if not url:
        pytest.skip("set CONFORMANCE_BASE_URL to run conformance tests")
    return url.rstrip("/")
EOF

# ---------------------------------------------------------------- rust / cargo
if [ "$WITH_RUST" = 1 ]; then
  rs_crates="core inference store server"
  ws_deps=$(for n in $rs_crates; do printf '%s-%s = { path = "rs/crates/%s" }\n' "$PREFIX" "$n" "$n"; done)

  write Cargo.toml <<EOF
[workspace]
resolver = "3"
members = ["rs/crates/*", "rs/xtask"]

[workspace.package]
edition = "2024"
rust-version = "1.85"
publish = false

[workspace.dependencies]
${ws_deps}

[workspace.lints.rust]
unsafe_code = "forbid"

[workspace.lints.clippy]
all = { level = "warn", priority = -1 }
EOF

  write rust-toolchain.toml <<'EOF'
[toolchain]
channel = "stable"   # pin to a concrete version once chosen
components = ["rustfmt", "clippy"]
EOF
  write rustfmt.toml <<'EOF'
edition = "2024"
EOF
  write .cargo/config.toml <<'EOF'
[alias]
xtask = "run --package xtask --"
EOF

  # rs_crate <name> [dependency names...]
  rs_crate() {
    local n="$1"; shift
    local deps="" d
    for d in "$@"; do deps+="${PREFIX}-${d}.workspace = true"$'\n'; done
    write "rs/crates/$n/Cargo.toml" <<EOF
[package]
name = "${PREFIX}-$n"
version = "0.0.0"
edition.workspace = true
rust-version.workspace = true
publish.workspace = true

[lints]
workspace = true

[dependencies]
${deps}
EOF
    write "rs/crates/$n/src/lib.rs" <<EOF
//! ${PREFIX}-$n
EOF
  }
  rs_crate core
  rs_crate inference core
  rs_crate store core
  rs_crate server core inference store

  write rs/xtask/Cargo.toml <<'EOF'
[package]
name = "xtask"
version = "0.0.0"
edition.workspace = true
rust-version.workspace = true
publish.workspace = true

[lints]
workspace = true
EOF
  write rs/xtask/src/main.rs <<'EOF'
//! Rust-specific dev tooling: `cargo xtask <command>`.
//! Language-neutral tooling belongs in `tools/` (Python) or the justfile.
fn main() {
    println!("xtask: no commands yet");
}
EOF
fi

# ---------------------------------------------------------------- justfile
rust_recipes=""
if [ "$WITH_RUST" = 1 ]; then
  rust_recipes='
rs-test:
    cargo test --workspace

rs-lint:
    cargo fmt --all --check
    cargo clippy --workspace --all-targets -- -D warnings
'
fi

write justfile <<EOF
default:
    @just --list

sync:
    uv sync

py-test:
    uv run pytest

py-lint:
    uv run ruff check .
    uv run ruff format --check .

# Black-box contract tests against a running server:
#   CONFORMANCE_BASE_URL=http://127.0.0.1:8000 just conformance
conformance:
    uv run --package ${PREFIX}-conformance pytest api/conformance
${rust_recipes}
EOF

# ---------------------------------------------------------------- finish
uv sync
if [ "$WITH_RUST" = 1 ]; then
  if command -v cargo >/dev/null; then cargo check --workspace; else echo "cargo not found: skipped cargo check"; fi
fi

cat <<EOF

Done. Next steps:
  - openspec init        (spec-driven workflow; creates openspec/)
  - review AGENTS.md; adjust the package prefix there if it is not "oa"
  - git add -A && git commit -m "Initial skeleton"
EOF
