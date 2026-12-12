import io
import os
import subprocess
import sys

import pytest
from aodev_core.logging import DEFAULT_LOG_FILE, setup_logging
from aodev_core.paths import user_directories
from loguru import logger


class TtyStream(io.StringIO):
    """A capture stream that reports itself as an interactive terminal."""

    def isatty(self) -> bool:
        return True


@pytest.fixture(autouse=True)
def reset_logger():
    yield
    logger.remove()


def read(path) -> str:
    return path.read_text(encoding="utf-8")


def test_default_log_file_uses_platform_log_directory() -> None:
    assert DEFAULT_LOG_FILE == user_directories().logs / "aodev.log"


def test_repeated_setup_replaces_the_previous_configuration(tmp_path) -> None:
    first = tmp_path / "first.log"
    second = tmp_path / "second.log"

    setup_logging(first)
    logger.info("first record")
    setup_logging(second)
    logger.info("second record")

    assert read(first).count("first record") == 1
    assert "second record" not in read(first)
    assert read(second).count("second record") == 1


def test_records_accumulate_across_runs(tmp_path) -> None:
    path = tmp_path / "aodev.log"

    setup_logging(path)
    logger.info("run one")
    setup_logging(path)
    logger.info("run two")

    content = read(path)
    assert "run one" in content
    assert "run two" in content


def test_missing_parent_directory_is_created(tmp_path) -> None:
    path = tmp_path / "nested" / "logs" / "aodev.log"

    setup_logging(path)
    logger.info("created")

    assert path.exists()
    assert "created" in read(path)


def test_logging_never_writes_to_stdout(tmp_path, capsys) -> None:
    setup_logging(tmp_path / "aodev.log", console=False)

    logger.info("hidden record")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_console_sink_writes_to_stderr_only(tmp_path, capsys) -> None:
    setup_logging(tmp_path / "aodev.log", console=True)

    logger.info("visible record")

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "visible record" in captured.err


def test_info_records_exclude_prompt_text(tmp_path) -> None:
    path = tmp_path / "aodev.log"
    setup_logging(path, level="INFO")

    logger.info("turn finished session_id={} outcome={}", "session-1", "finished")
    logger.debug("prompt {}", "SECRET_PROMPT_TEXT")

    content = read(path)
    assert "session-1" in content
    assert "finished" in content
    assert "SECRET_PROMPT_TEXT" not in content


def test_invalid_level_is_rejected(tmp_path) -> None:
    with pytest.raises(ValueError):
        setup_logging(tmp_path / "aodev.log", level="NOT_A_LEVEL")


def test_import_has_no_side_effects(tmp_path) -> None:
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)

    result = subprocess.run(
        [sys.executable, "-c", "import aodev_core.logging"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0
    assert result.stderr == ""
    assert not (tmp_path / "logs").exists()


def test_console_levels_use_the_color_palette(tmp_path, capsys) -> None:
    setup_logging(tmp_path / "aodev.log", console=True, colorize=True)

    logger.info("info record")
    logger.warning("warning record")
    logger.error("error record")

    captured = capsys.readouterr()
    assert "\x1b[36minfo record\x1b[0m" in captured.err
    assert "\x1b[33mwarning record\x1b[0m" in captured.err
    assert "\x1b[31merror record\x1b[0m" in captured.err


def test_log_file_has_no_ansi(tmp_path) -> None:
    path = tmp_path / "aodev.log"
    setup_logging(path, console=True, colorize=True)

    logger.info("info record")
    logger.warning("warning record")
    logger.error("error record")

    assert "\x1b[" not in read(path)


def test_console_color_is_detected_on_a_tty(tmp_path, monkeypatch) -> None:
    stream = TtyStream()
    monkeypatch.delenv("NO_COLOR", raising=False)
    monkeypatch.setattr(sys, "stderr", stream)

    setup_logging(tmp_path / "aodev.log", console=True)
    logger.info("colored record")

    assert "\x1b[36m" in stream.getvalue()


def test_no_color_environment_keeps_the_console_plain(tmp_path, monkeypatch) -> None:
    stream = TtyStream()
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setattr(sys, "stderr", stream)

    setup_logging(tmp_path / "aodev.log", console=True)
    logger.info("plain record")

    assert "plain record" in stream.getvalue()
    assert "\x1b[" not in stream.getvalue()
