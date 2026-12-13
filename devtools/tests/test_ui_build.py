import subprocess
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import pytest
from aodev_devtools import ui_build
from aodev_devtools.ui_build import ensure_ui_build


def test_build_freshness_and_installation(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (tmp_path / "api").mkdir()
    for path in (
        web / "src/app.ts",
        web / "package.json",
        web / "pnpm-lock.yaml",
        tmp_path / "api/openapi.yaml",
    ):
        path.write_text("initial")
    calls: list[list[str]] = []

    def run(args: list[str], **kwargs: object) -> None:
        calls.append(args)
        if args[1] == "install":
            (web / "node_modules").mkdir(exist_ok=True)
        if args[1] == "build":
            (web / "dist/index.html").write_text("built")

    with patch("aodev_devtools.ui_build._run", side_effect=run):
        assert ensure_ui_build(tmp_path)
        assert [c[1] for c in calls] == ["install", "gen", "build"]
        calls.clear()
        assert not ensure_ui_build(tmp_path)
        assert calls == []
        (web / "src/app.ts").write_text("changed")
        assert ensure_ui_build(tmp_path)
        assert [c[1] for c in calls] == ["gen", "build"]
        calls.clear()
        assert ensure_ui_build(tmp_path, rebuild=True)
        assert [c[1] for c in calls] == ["gen", "build"]
        calls.clear()
        (web / "pnpm-lock.yaml").write_text("changed")
        assert ensure_ui_build(tmp_path)
        assert [c[1] for c in calls] == ["install", "gen", "build"]


def test_failed_rebuild_is_not_stamped(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (web / "node_modules").mkdir()
    (tmp_path / "api").mkdir()
    (web / "pnpm-lock.yaml").write_text("lock")
    (tmp_path / "api/openapi.yaml").write_text("contract")

    def run(args: list[str], **kwargs: object) -> None:
        if args[1] == "build":
            (web / "dist/index.html").write_text("built")

    with patch("aodev_devtools.ui_build._run", side_effect=run):
        assert ensure_ui_build(tmp_path)
    with patch(
        "aodev_devtools.ui_build._run",
        side_effect=subprocess.CalledProcessError(1, "pnpm"),
    ):
        with pytest.raises(subprocess.CalledProcessError):
            ensure_ui_build(tmp_path, rebuild=True)
    with patch("aodev_devtools.ui_build._run", side_effect=run):
        assert ensure_ui_build(tmp_path)


def test_build_receives_explicit_metadata_overrides(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (web / "node_modules").mkdir()
    (web / "pnpm-lock.yaml").write_text("lock")
    (tmp_path / "api").mkdir()
    (tmp_path / "api/openapi.yaml").write_text("contract")
    build_envs: list[dict[str, str]] = []

    def run(args: list[str], **kwargs: object) -> None:
        if args[1] == "build":
            build_envs.append(kwargs["env"])
            (web / "dist/index.html").write_text("built")

    with (
        patch.dict(
            ui_build.os.environ,
            {"BUILD_TIME": "2026-12-14T00:00:00Z", "COMMIT": "abc123"},
            clear=True,
        ),
        patch("aodev_devtools.ui_build._git_commit") as git_commit,
        patch("aodev_devtools.ui_build._run", side_effect=run),
    ):
        assert ensure_ui_build(tmp_path)

    git_commit.assert_not_called()
    assert build_envs[0]["BUILD_TIME"] == "2026-12-14T00:00:00Z"
    assert build_envs[0]["COMMIT"] == "abc123"


def test_build_sets_time_without_commit_outside_git_checkout(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (web / "node_modules").mkdir()
    (web / "pnpm-lock.yaml").write_text("lock")
    (tmp_path / "api").mkdir()
    (tmp_path / "api/openapi.yaml").write_text("contract")
    build_envs: list[dict[str, str]] = []

    def run(args: list[str], **kwargs: object) -> None:
        if args[1] == "build":
            build_envs.append(kwargs["env"])
            (web / "dist/index.html").write_text("built")

    with (
        patch.dict(ui_build.os.environ, {}, clear=True),
        patch("aodev_devtools.ui_build._git_commit", return_value=None),
        patch("aodev_devtools.ui_build._run", side_effect=run),
    ):
        assert ensure_ui_build(tmp_path)

    build_env = build_envs[0]
    assert "COMMIT" not in build_env
    datetime.fromisoformat(build_env["BUILD_TIME"])


def test_git_commit_change_invalidates_cached_build(tmp_path: Path) -> None:
    web = tmp_path / "web"
    (web / "src").mkdir(parents=True)
    (web / "node_modules").mkdir()
    (web / "pnpm-lock.yaml").write_text("lock")
    (tmp_path / "api").mkdir()
    (tmp_path / "api/openapi.yaml").write_text("contract")
    builds = 0
    build_commits: list[str] = []

    def run(args: list[str], **kwargs: object) -> None:
        nonlocal builds
        if args[1] == "build":
            builds += 1
            build_commits.append(kwargs["env"]["COMMIT"])
            (web / "dist/index.html").write_text("built")

    with (
        patch.dict(ui_build.os.environ, {}, clear=True),
        patch("aodev_devtools.ui_build._git_commit", side_effect=["first", "second"]),
        patch("aodev_devtools.ui_build._run", side_effect=run),
    ):
        assert ensure_ui_build(tmp_path)
        assert ensure_ui_build(tmp_path)

    assert builds == 2
    assert build_commits == ["first", "second"]
