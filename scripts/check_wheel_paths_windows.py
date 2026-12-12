"""Check only the installed wheel's Windows directory mapping."""

from __future__ import annotations

import os
from pathlib import Path

from aodev_core.paths import user_directories


def main() -> int:
    app_data = os.environ.get("APPDATA")
    local_app_data = os.environ.get("LOCALAPPDATA")
    if not app_data or not local_app_data:
        raise RuntimeError("Windows APPDATA and LOCALAPPDATA folders are unavailable")

    directories = user_directories()
    expected_config = Path(app_data) / "aodev"
    expected_local = Path(local_app_data) / "aodev"
    expected_cache = expected_local / "Cache"
    expected = {
        "config": expected_config,
        "data": expected_local,
        "state": expected_local,
        "logs": expected_local,
        "cache": expected_cache,
    }
    actual = {
        "config": directories.config,
        "data": directories.data,
        "state": directories.state,
        "logs": directories.logs,
        "cache": directories.cache,
    }
    for name, path in expected.items():
        if os.path.normcase(str(actual[name])) != os.path.normcase(str(path)):
            raise RuntimeError(f"Unexpected Windows {name} directory: {actual[name]} != {path}")
    print("installed wheel Windows path check: OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
