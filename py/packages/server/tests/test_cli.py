from types import SimpleNamespace

from aodev_core.domain import AgentConfig
from aodev_core.events import TurnFailed, TurnFailureReason
from aodev_server import cli
from typer.testing import CliRunner

runner = CliRunner()


class FailingLoop:
    async def run(self, agent, session_id, user_input):
        yield TurnFailed(reason=TurnFailureReason.BACKEND_ERROR, detail="boom")


def test_run_prints_the_reply_and_exits_zero(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert "[stub-inference backend=stub]" in result.stdout
    assert "user: hello" in result.stdout
    assert "No real inference was performed." in result.stdout


def test_run_failure_prints_reason_and_detail_to_stderr(tmp_path, monkeypatch) -> None:
    async def fake_build_stub_graph(**kwargs):
        return SimpleNamespace(
            loop=FailingLoop(),
            agent=AgentConfig(id="agent-1", name="aodev"),
            session_id="session-1",
        )

    monkeypatch.setattr(cli, "build_stub_graph", fake_build_stub_graph)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "backend_error" in result.stderr
    assert "boom" in result.stderr


def test_max_steps_zero_is_a_usage_error(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--max-steps", "0", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


def test_stdout_carries_only_the_reply_with_logging_and_events(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--verbose",
            "--show-events",
        ],
    )

    assert result.exit_code == 0
    assert "INFO" not in result.stdout
    assert "TurnStarted" not in result.stdout
    assert "TurnFinished" not in result.stdout
    assert "user: hello" in result.stdout
    assert "TurnStarted" in result.stderr
    assert "INFO" in result.stderr


def test_chat_shares_history_between_lines(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="first line\nsecond line\n",
    )

    assert result.exit_code == 0
    assert "user: first line" in result.stdout
    assert "assistant: [stub-inference backend=stub]" in result.stdout
    assert "user: second line" in result.stdout


def test_chat_stops_at_a_blank_line(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="first line\n\nafter blank\n",
    )

    assert result.exit_code == 0
    assert result.stdout.count("[stub-inference") == 1
    assert "after blank" not in result.stdout


def test_chat_stops_at_end_of_input(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="only line\n",
    )

    assert result.exit_code == 0
    assert result.stdout.count("[stub-inference") == 1
    assert "user: only line" in result.stdout


def test_option_overrides_environment(tmp_path, monkeypatch) -> None:
    recorded = {}

    def fake_setup(log_file, level, console):
        recorded["log_file"] = log_file
        recorded["level"] = level

    monkeypatch.setattr(cli, "setup_logging", fake_setup)
    env_file = tmp_path / "env.log"
    option_file = tmp_path / "option.log"

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(option_file),
            "--log-level",
            "INFO",
        ],
        env={"AODEV_LOG_FILE": str(env_file), "AODEV_LOG_LEVEL": "DEBUG"},
    )

    assert result.exit_code == 0
    assert recorded["log_file"] == option_file
    assert recorded["level"] == "INFO"


def test_environment_overrides_defaults(tmp_path, monkeypatch) -> None:
    recorded = {}

    def fake_setup(log_file, level, console):
        recorded["log_file"] = log_file
        recorded["level"] = level

    monkeypatch.setattr(cli, "setup_logging", fake_setup)
    env_file = tmp_path / "env.log"

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello"],
        env={"AODEV_LOG_FILE": str(env_file), "AODEV_LOG_LEVEL": "DEBUG"},
    )

    assert result.exit_code == 0
    assert recorded["log_file"] == env_file
    assert recorded["level"] == "DEBUG"


def test_invalid_log_level_is_a_usage_error(tmp_path, monkeypatch) -> None:
    def fail_if_wired(**kwargs):
        raise AssertionError("the command body must not run")

    monkeypatch.setattr(cli, "build_stub_graph", fail_if_wired)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-level", "NOT_A_LEVEL"],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


def test_event_lines_are_cyan_when_color_is_forced(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--show-events",
        ],
        color=True,
    )

    assert result.exit_code == 0
    assert "TurnStarted" in result.stderr
    assert "\x1b[36m" in result.stderr
    assert "\x1b[" not in result.stdout


def test_failure_is_red_when_color_is_forced(tmp_path, monkeypatch) -> None:
    async def fake_build_stub_graph(**kwargs):
        return SimpleNamespace(
            loop=FailingLoop(),
            agent=AgentConfig(id="agent-1", name="aodev"),
            session_id="session-1",
        )

    monkeypatch.setattr(cli, "build_stub_graph", fake_build_stub_graph)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
        color=True,
    )

    assert result.exit_code == 1
    assert "backend_error" in result.stderr
    assert "\x1b[31m" in result.stderr
    assert "\x1b[" not in result.stdout


def test_piped_output_has_no_ansi(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--verbose",
            "--show-events",
        ],
    )

    assert result.exit_code == 0
    assert "\x1b[" not in result.stdout
    assert "\x1b[" not in result.stderr


def test_no_color_environment_disables_color(tmp_path) -> None:
    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--log-file",
            str(tmp_path / "aodev.log"),
            "--show-events",
        ],
        env={"NO_COLOR": "1"},
        color=True,
    )

    assert result.exit_code == 0
    assert "TurnStarted" in result.stderr
    assert "\x1b[" not in result.stderr
