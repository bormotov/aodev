"""Platform-aware per-user directories used by Aodev entry points."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from platformdirs import PlatformDirs


@dataclass(frozen=True, slots=True)
class UserDirectories:
    """Resolved locations for user-owned Aodev files."""

    config: Path
    data: Path
    state: Path
    logs: Path
    cache: Path


def user_directories() -> UserDirectories:
    """Return platform-standard directories without creating them."""

    roaming = PlatformDirs("aodev", appauthor=False, roaming=True)
    local = PlatformDirs("aodev", appauthor=False)
    log_dirs = PlatformDirs("aodev", appauthor=False, opinion=False)
    return UserDirectories(
        config=Path(roaming.user_config_dir),
        data=Path(local.user_data_dir),
        state=Path(log_dirs.user_log_dir),
        logs=Path(log_dirs.user_log_dir),
        cache=Path(local.user_cache_dir),
    )
