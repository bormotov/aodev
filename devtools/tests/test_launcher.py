import argparse
import signal
from pathlib import Path
from unittest.mock import patch

import pytest
from aodev_devtools import launcher


def options(command: str = "dev") -> argparse.Namespace:
    return argparse.Namespace(
        command=command,
        no_open=True,
        port=None,
        config=[],
        db=None,
        rebuild=False,
        ui_build_done=False,
    )


class Child:
    def __init__(self, status: int | None = None) -> None:
        self.status = status

    def poll(self) -> int | None:
        return self.status

    @property
    def returncode(self) -> int | None:
        return self.status


def test_child_crash_stops_children(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    child = Child(7)
    with (
        patch.object(launcher, "_available"),
        patch.object(launcher, "_start", return_value=child),
        patch.object(launcher, "_stop") as stop,
    ):
        assert launcher.launch(options(), tmp_path, []) == 1
    stop.assert_called_once_with([child])
    output = capsys.readouterr().err
    assert "exited unexpectedly" in output
    assert "no diagnostic output" in output


def test_api_failure_is_repeated_in_launcher_error(tmp_path: Path, capsys: pytest.CaptureFixture):
    child = Child(2)

    def start(name, _args, _cwd, lines, env=None):
        del env
        child._aodev_process_name = name
        lines.put((name, "configuration error: workspace.root /work is not writable"))
        lines.put((name, "https://127.0.0.1/#token=must-not-leak"))
        return child

    with (
        patch.object(launcher, "ensure_ui_build"),
        patch.object(launcher, "_available"),
        patch.object(launcher, "_start", side_effect=start),
        patch.object(launcher, "_stop"),
    ):
        assert launcher.launch(options(command="up"), tmp_path, []) == 1

    output = capsys.readouterr().err
    assert "configuration error: workspace.root /work is not writable" in output
    assert "Recent api output" in output
    assert "preceding" not in output
    assert "must-not-leak" not in output


def test_up_skips_ui_build_when_just_already_built_it(tmp_path: Path) -> None:
    child = Child(1)
    args = options(command="up")
    args.ui_build_done = True
    args.rebuild = True
    with (
        patch.object(launcher, "ensure_ui_build") as build,
        patch.object(launcher, "_available"),
        patch.object(launcher, "_start", return_value=child),
        patch.object(launcher, "_stop"),
    ):
        assert launcher.launch(args, tmp_path, []) == 1
    build.assert_not_called()


def test_timeout_stops_children(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    child = Child()
    with (
        patch.object(launcher, "TIMEOUT", 0),
        patch.object(launcher, "_available"),
        patch.object(launcher, "_start", return_value=child),
        patch.object(launcher, "_stop") as stop,
    ):
        assert launcher.launch(options(), tmp_path, []) == 1
    stop.assert_called_once_with([child])
    assert "Timed out" in capsys.readouterr().err


def test_busy_port_reports_option(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    with patch.object(launcher.socket.socket, "bind", side_effect=OSError("busy")):
        assert launcher.launch(options(), tmp_path, []) == 1
    assert "AODEV_VITE_PORT" in capsys.readouterr().err


def test_stop_escalates_to_kill() -> None:
    child = Child()
    child.pid = 123  # type: ignore[attr-defined]
    child.wait = lambda timeout=None: None  # type: ignore[attr-defined,method-assign]
    with patch.object(launcher.os, "killpg") as kill:
        launcher._stop([child])  # type: ignore[list-item]
    assert kill.call_args_list[0].args == (123, signal.SIGTERM)
    assert kill.call_args_list[1].args == (123, signal.SIGKILL)


@pytest.mark.parametrize("signum", [signal.SIGINT, signal.SIGTERM])
def test_ready_dev_forwards_options_and_cleans_up_on_signal(
    tmp_path: Path, signum: int, capsys: pytest.CaptureFixture
) -> None:
    handlers = {}
    children = [Child(), Child()]
    starts = []

    def register(sig: int, handler: object) -> object:
        previous = handlers.get(sig, signal.SIG_DFL)
        handlers[sig] = handler
        return previous

    def start(name: str, args: list[str], cwd: Path, lines: object, env: object = None) -> Child:
        starts.append((name, args, cwd, env))
        return children[len(starts) - 1]

    class Lines:
        count = 0

        def get(self, timeout: float) -> tuple[str, str]:
            self.count += 1
            if self.count == 1:
                return ("api", "http://127.0.0.1:8123/#token=secret")
            handlers[signum](signum, None)
            raise launcher.queue.Empty

    class Response:
        status = 200

        def __enter__(self) -> "Response":
            return self

        def __exit__(self, *args: object) -> None:
            pass

    args = options()
    args.port = 8123
    args.config = ["base.toml", "override.toml"]
    args.db = "data.db"
    args.no_open = False
    with (
        patch.object(launcher.signal, "signal", side_effect=register),
        patch.object(launcher.queue, "Queue", return_value=Lines()),
        patch.object(launcher, "_available"),
        patch.object(launcher, "_start", side_effect=start),
        patch.object(launcher, "_stop") as stop,
        patch.object(launcher.urllib.request, "urlopen", return_value=Response()),
        patch.object(launcher.webbrowser, "open", return_value=True) as browser,
    ):
        assert launcher.launch(args, tmp_path, ["--verbose"]) == 128 + signum
    assert starts[0][1] == [
        "aodev",
        "serve",
        "--port",
        "8123",
        "--db",
        "data.db",
        "--config",
        "base.toml",
        "--config",
        "override.toml",
        "--verbose",
    ]
    assert starts[1][3]["AODEV_API_ORIGIN"] == "http://127.0.0.1:8123"
    browser.assert_called_once_with("http://127.0.0.1:5173/#token=secret")
    stop.assert_called_once_with(children)
    assert capsys.readouterr().err.count("token=secret") == 1
