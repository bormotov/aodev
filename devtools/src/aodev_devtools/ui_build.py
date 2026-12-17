"""Build the web UI when its inputs change."""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path


def _run(args: list[str], *, cwd: Path, env: dict[str, str] | None = None) -> None:
    process = subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    try:
        assert process.stdout is not None
        for line in process.stdout:
            prefix = "[build]"
            if sys.stderr.isatty() and "NO_COLOR" not in os.environ:
                prefix = f"\033[36m{prefix}\033[0m"
            print(f"{prefix} {line.rstrip()}", file=sys.stderr, flush=True)
        status = process.wait()
    except BaseException:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        except ProcessLookupError:
            process.wait()
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        raise
    if status:
        raise subprocess.CalledProcessError(status, args)


def _digest(root: Path, paths: list[Path]) -> str:
    digest = hashlib.sha256()
    files = sorted(
        p for path in paths for p in ([path] if path.is_file() else path.rglob("*")) if p.is_file()
    )
    for path in files:
        name = str(path.relative_to(root)).encode()
        content = path.read_bytes()
        digest.update(len(name).to_bytes(8, "big"))
        digest.update(name)
        digest.update(len(content).to_bytes(8, "big"))
        digest.update(content)
    return digest.hexdigest()


def _git_commit(root: Path) -> str | None:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    commit = result.stdout.strip()
    return commit or None


def ensure_ui_build(root: Path, *, rebuild: bool = False) -> bool:
    web = root / "web"
    dist = web / "dist"
    stamp = dist / ".aodev-build.json"
    lock = web / "pnpm-lock.yaml"
    inputs = [web / "src", web / "package.json", lock, root / "api/openapi.yaml"]
    inputs += [
        web / name
        for name in (
            "index.html",
            "vite.config.ts",
            "tsconfig.json",
            "tsconfig.app.json",
            "tsconfig.node.json",
            "pnpm-workspace.yaml",
            ".node-version",
            "scripts",
        )
        if (web / name).exists()
    ]
    commit_override = os.environ.get("COMMIT")
    commit = commit_override if commit_override is not None else _git_commit(root)
    build_time_override = os.environ.get("BUILD_TIME")
    build_identity = json.dumps(
        {"commit": commit, "build_time": build_time_override},
        sort_keys=True,
        ensure_ascii=False,
    )
    current = hashlib.sha256(f"{_digest(root, inputs)}\0{build_identity}".encode()).hexdigest()
    lock_hash = _digest(root, [lock])
    try:
        previous = json.loads(stamp.read_text(encoding="utf-8"))
        if not isinstance(previous, dict):
            previous = {}
    except (OSError, ValueError):
        previous = {}
    if not rebuild and (dist / "index.html").is_file() and previous.get("inputs") == current:
        return False
    if not (web / "node_modules").is_dir() or previous.get("lock") != lock_hash:
        _run(["pnpm", "install", "--frozen-lockfile"], cwd=web)
    # Invalidate the old success marker before generation or build can modify output.
    dist.mkdir(parents=True, exist_ok=True)
    stamp.write_text(json.dumps({"lock": lock_hash}, ensure_ascii=False) + "\n", encoding="utf-8")
    _run(["pnpm", "gen"], cwd=web)
    build_env = os.environ.copy()
    build_env["BUILD_TIME"] = (
        build_time_override if build_time_override is not None else datetime.now(UTC).isoformat()
    )
    if commit is None:
        build_env.pop("COMMIT", None)
    else:
        build_env["COMMIT"] = commit
    _run(["pnpm", "build"], cwd=web, env=build_env)
    dist.mkdir(parents=True, exist_ok=True)
    stamp.write_text(
        json.dumps({"inputs": current, "lock": lock_hash}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return True
