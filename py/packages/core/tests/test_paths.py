from pathlib import Path

from aodev_core.paths import user_directories
from platformdirs.unix import Unix


def test_user_directories_use_config_data_state_and_cache_roots(monkeypatch) -> None:
    calls: list[dict[str, object]] = []

    class FakePlatformDirs:
        def __init__(self, appname: str, **kwargs: object) -> None:
            assert appname == "aodev"
            calls.append(kwargs)

        @property
        def user_config_dir(self) -> str:
            return "/user/config/aodev"

        @property
        def user_data_dir(self) -> str:
            return "/user/data/aodev"

        @property
        def user_state_dir(self) -> str:
            return "/user/state/aodev"

        @property
        def user_log_dir(self) -> str:
            return "/user/state/aodev"

        @property
        def user_cache_dir(self) -> str:
            return "/user/cache/aodev"

    monkeypatch.setattr("aodev_core.paths.PlatformDirs", FakePlatformDirs)

    directories = user_directories()

    assert directories.config == Path("/user/config/aodev")
    assert directories.data == Path("/user/data/aodev")
    assert directories.state == Path("/user/state/aodev")
    assert directories.logs == Path("/user/state/aodev")
    assert directories.cache == Path("/user/cache/aodev")
    assert calls == [
        {"appauthor": False, "roaming": True},
        {"appauthor": False},
        {"appauthor": False, "opinion": False},
    ]


def test_user_directories_do_not_create_any_paths(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr("aodev_core.paths.PlatformDirs", Unix)

    directories = user_directories()

    assert directories.config == tmp_path / "config" / "aodev"
    assert directories.data == tmp_path / "data" / "aodev"
    assert directories.state == tmp_path / "state" / "aodev"
    assert directories.cache == tmp_path / "cache" / "aodev"
    assert all(
        not path.exists()
        for path in (directories.config, directories.data, directories.state, directories.cache)
    )
