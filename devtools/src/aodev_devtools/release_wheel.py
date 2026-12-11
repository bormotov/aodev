"""Build and validate the single-file Python release distribution."""

from __future__ import annotations

import argparse
import email
import shutil
import subprocess
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PACKAGES = ("core", "inference", "store", "server")


def _requirements() -> tuple[list[str], list[str]]:
    required: list[str] = []
    apple_fm: list[str] = []
    for package in PACKAGES:
        manifest = tomllib.loads(
            (ROOT / "py" / "packages" / package / "pyproject.toml").read_text()
        )["project"]
        required.extend(
            dependency
            for dependency in manifest.get("dependencies", [])
            if not dependency.lower().startswith("aodev-")
        )
        apple_fm.extend(manifest.get("optional-dependencies", {}).get("apple-fm", []))
    return sorted(set(required)), sorted(set(apple_fm))


def _manifest(version: str) -> str:
    required, apple_fm = _requirements()
    dependencies = "\n".join(f'  "{item}",' for item in required)
    optional = "\n".join(f'  "{item}",' for item in apple_fm)
    return f'''[project]
name = "aodev"
version = "{version}"
description = "Agent platform exposed as an HTTP API"
requires-python = ">=3.12"
dependencies = [
{dependencies}
]

[project.optional-dependencies]
apple-fm = [
{optional}
]

[project.scripts]
aodev = "aodev_server.cli:app"

[build-system]
requires = ["uv_build>=0.11.21,<0.12.0"]
build-backend = "uv_build"

[tool.uv.build-backend]
module-name = ["aodev_core", "aodev_inference", "aodev_store", "aodev_server"]
namespace = true
source-exclude = ["**/tests/**", "**/__pycache__/**"]
wheel-exclude = ["**/tests/**", "**/__pycache__/**"]
'''


def _validate(wheel: Path, version: str) -> None:
    expected = f"aodev-{version}-py3-none-any.whl"
    if wheel.name != expected:
        raise RuntimeError(f"unexpected wheel name: {wheel.name}; expected {expected}")
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        metadata_path = next(name for name in names if name.endswith(".dist-info/METADATA"))
        metadata = email.message_from_bytes(archive.read(metadata_path))
        if metadata.get("Version") != version:
            raise RuntimeError("wheel metadata version does not match VERSION")
        if metadata.get("Requires-Python") != ">=3.12":
            raise RuntimeError("wheel Python requirement is missing or incorrect")
        entry_points = next(
            (name for name in names if name.endswith(".dist-info/entry_points.txt")), None
        )
        if entry_points is None or b"aodev = aodev_server.cli:app" not in archive.read(
            entry_points
        ):
            raise RuntimeError("wheel is missing the aodev console entry point")
        if metadata.get_all("Requires-Dist") is None or not any(
            item.lower().startswith("llama-cpp-python")
            for item in metadata.get_all("Requires-Dist", [])
        ):
            raise RuntimeError("llama-cpp-python must be a required runtime dependency")
        requirements = metadata.get_all("Requires-Dist", [])
        if any(item.lower().startswith("aodev-") for item in requirements):
            raise RuntimeError("wheel metadata contains an internal Aodev dependency")
        required_paths = (
            "aodev_server/web/index.html",
            "aodev_server/built_in_documentation/manifest.json",
            "aodev_server/built_in_skills/.agents/skills/using-memory/SKILL.md",
            "aodev_server/cli.py",
            "aodev_core/",
            "aodev_inference/",
            "aodev_store/",
        )
        missing = [
            path for path in required_paths if not any(name.startswith(path) for name in names)
        ]
        if missing:
            raise RuntimeError("wheel is missing required package resources: " + ", ".join(missing))
        if not any(
            "apple-foundation-models" in item and "extra ==" in item for item in requirements
        ):
            raise RuntimeError("Apple Foundation Models optional extra is missing")


def build(output: Path) -> Path:
    version = (ROOT / "VERSION").read_text(encoding="utf-8").strip()
    subprocess.run(["uv", "run", "aodev-devtools", "version", "check"], cwd=ROOT, check=True)
    subprocess.run(["uv", "run", "aodev-devtools", "docs", "build"], cwd=ROOT, check=True)
    subprocess.run(["pnpm", "install", "--frozen-lockfile"], cwd=ROOT / "web", check=True)
    subprocess.run(["pnpm", "gen"], cwd=ROOT / "web", check=True)
    subprocess.run(["pnpm", "build"], cwd=ROOT / "web", check=True)
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aodev-wheel-") as temporary:
        stage = Path(temporary)
        source = stage / "src"
        source.mkdir()
        for package in PACKAGES:
            shutil.copytree(
                ROOT / "py" / "packages" / package / "src" / f"aodev_{package}",
                source / f"aodev_{package}",
            )
        shutil.copytree(ROOT / "web" / "dist", source / "aodev_server" / "web")
        (stage / "pyproject.toml").write_text(_manifest(version), encoding="utf-8")
        subprocess.run(
            ["uv", "build", "--wheel", "--out-dir", str(output.resolve()), str(stage)],
            cwd=ROOT,
            check=True,
        )
    wheels = list(output.glob(f"aodev-{version}-py3-none-any.whl"))
    if len(wheels) != 1:
        raise RuntimeError(f"expected one canonical Aodev wheel in {output}, found {len(wheels)}")
    _validate(wheels[0], version)
    return wheels[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=ROOT / "dist")
    args = parser.parse_args(argv)
    print(build(args.output))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
