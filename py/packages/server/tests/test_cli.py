"""Tests for the `aodev` CLI."""

from types import SimpleNamespace

from aodev_core.domain import AgentConfig, BackendConfig, Message
from aodev_core.events import ModelDelta, TurnFailed, TurnFailureReason, TurnFinished, TurnStarted
from aodev_inference import StubInferenceBackend
from aodev_server import cli
from aodev_server.config import ConfigError, LoadedBackends
from typer.testing import CliRunner

runner = CliRunner()


class FailingLoop:
    async def run(self, agent, session_id, user_input):
        yield TurnFailed(reason=TurnFailureReason.BACKEND_ERROR, detail="boom")


class ScriptedLoop:
    """A loop that streams scripted text deltas."""

    def __init__(self, text: str = "hello back"):
        self._text = text

    async def run(self, agent, session_id, user_input):
        yield TurnStarted(turn_id="t-1", session_id=session_id, agent_id=agent.id)
        for chunk in self._text.split(" "):
            yield ModelDelta(step=1, text=chunk + " ")
        message = Message(id="m-1", role="assistant", content=self._text)
        yield TurnFinished(message=message)


_VALID_BACKEND_IDS = {"stub", "other"}


async def build_graph_stub(backends, backend_id, *, system_prompt="", max_steps=8, session_id="s"):
    if backend_id not in _VALID_BACKEND_IDS:
        raise ConfigError(f"unknown backend id {backend_id!r}")
    return SimpleNamespace(
        loop=ScriptedLoop(),
        agent=AgentConfig(id="agent-1", name="aodev", backend_id=backend_id),
        session_id=session_id,
    )


async def build_graph_failing(
    backends, backend_id, *, system_prompt="", max_steps=8, session_id="s"
):
    return SimpleNamespace(
        loop=FailingLoop(),
        agent=AgentConfig(id="agent-1", name="aodev", backend_id=backend_id),
        session_id=session_id,
    )


def make_loaded_backends():
    stub = StubInferenceBackend("stub")
    return LoadedBackends(
        configs=(
            BackendConfig(id="stub", kind="stub"),
            BackendConfig(id="other", kind="stub"),
        ),
        backends={"stub": stub, "other": stub},
    )


def test_run_prints_the_reply_and_exits_zero(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert "hello back" in result.stdout


def test_run_failure_prints_reason_and_detail_to_stderr(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_failing)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 1
    assert result.stdout == ""
    assert "backend_error" in result.stderr
    assert "boom" in result.stderr


def test_max_steps_zero_is_a_usage_error(tmp_path):
    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--max-steps", "0", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


def test_stdout_carries_only_the_reply_with_logging_and_events(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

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
    assert "hello back" in result.stdout
    assert "TurnStarted" not in result.stdout
    assert "TurnStarted" in result.stderr


def test_chat_shares_history_between_lines(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="first line\nsecond line\n",
    )

    assert result.exit_code == 0
    assert "hello back" in result.stdout


def test_chat_stops_at_a_blank_line(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="first line\n\nafter blank\n",
    )

    assert result.exit_code == 0
    assert result.stdout.count("hello back") == 1
    assert "after blank" not in result.stdout


def test_chat_stops_at_end_of_input(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["chat", "--log-file", str(tmp_path / "aodev.log")],
        input="only line\n",
    )

    assert result.exit_code == 0
    assert result.stdout.count("hello back") == 1


def test_option_overrides_environment(tmp_path, monkeypatch):
    recorded = {}

    def fake_setup(log_file, level, console):
        recorded["log_file"] = log_file
        recorded["level"] = level

    monkeypatch.setattr(cli, "setup_logging", fake_setup)
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)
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


def test_environment_overrides_defaults(tmp_path, monkeypatch):
    recorded = {}

    def fake_setup(log_file, level, console):
        recorded["log_file"] = log_file
        recorded["level"] = level

    monkeypatch.setattr(cli, "setup_logging", fake_setup)
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)
    env_file = tmp_path / "env.log"

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello"],
        env={"AODEV_LOG_FILE": str(env_file), "AODEV_LOG_LEVEL": "DEBUG"},
    )

    assert result.exit_code == 0
    assert recorded["log_file"] == env_file
    assert recorded["level"] == "DEBUG"


def test_invalid_log_level_is_a_usage_error(tmp_path, monkeypatch):
    def fail_if_wired(**kwargs):
        raise AssertionError("the command body must not run")

    monkeypatch.setattr(cli, "build_graph", fail_if_wired)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-level", "NOT_A_LEVEL"],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


def test_event_lines_are_cyan_when_color_is_forced(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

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
    assert "TurnStarted" in result.stderr or "ModelDelta" in result.stderr
    assert "\x1b[36m" in result.stderr
    assert "\x1b[" not in result.stdout


def test_failure_is_red_when_color_is_forced(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_failing)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
        color=True,
    )

    assert result.exit_code == 1
    assert "backend_error" in result.stderr
    assert "\x1b[31m" in result.stderr
    assert "\x1b[" not in result.stdout


def test_piped_output_has_no_ansi(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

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


def test_no_color_environment_disables_color(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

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
    assert "TurnStarted" in result.stderr or "ModelDelta" in result.stderr
    assert "\x1b[" not in result.stderr


def test_config_error_exits_two(tmp_path, monkeypatch):
    def fail_load(config=None):
        raise ConfigError("bad config file")

    monkeypatch.setattr(cli, "load_backends", fail_load)

    result = runner.invoke(
        app=cli.app,
        args=["run", "hello", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "configuration error" in result.stderr


def test_unknown_backend_exits_two(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=[
            "run",
            "hello",
            "--backend",
            "no-such-backend",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 2
    assert result.stdout == ""
    assert "unknown backend" in result.stderr


def test_backends_list(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert "stub" in result.stderr


def test_backends_list_default_stub(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "build_graph", build_graph_stub)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""


def test_backends_check_ready(tmp_path, monkeypatch):
    loaded = make_loaded_backends()

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends", fake_load)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "stub", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""


def test_backends_check_unknown_id_exits_two(tmp_path, monkeypatch):
    loaded = make_loaded_backends()

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends", fake_load)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "no-such", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 2
    assert result.stdout == ""


class LoadableBackend:
    """A mock backend that simulates loading a model."""

    def __init__(self, load_called: bool = False) -> None:
        self.load_called = load_called

    async def check(self, load: bool = False):
        self.load_called = load
        from aodev_core.domain import BackendStatus

        if load:
            return BackendStatus(
                ok=True,
                detail="model /models/llama.gguf is available "
                "(loaded in 123ms, GPU offload: n_gpu_layers=-1)",
            )
        return BackendStatus(ok=True, detail="model /models/llama.gguf is available (100 bytes)")


def test_backends_check_load_llamacpp(tmp_path, monkeypatch):
    backend = LoadableBackend(load_called=False)
    loaded = LoadedBackends(
        configs=(BackendConfig(id="llamacpp", kind="llamacpp"),),
        backends={"llamacpp": backend},
    )

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends", fake_load)

    result = runner.invoke(
        app=cli.app,
        args=[
            "backends",
            "check",
            "llamacpp",
            "--load",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert backend.load_called is True
    assert "loaded in 123ms" in result.stderr


def test_backends_check_without_load_does_not_load(tmp_path, monkeypatch):
    backend = LoadableBackend(load_called=False)
    loaded = LoadedBackends(
        configs=(BackendConfig(id="llamacpp", kind="llamacpp"),),
        backends={"llamacpp": backend},
    )

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends", fake_load)

    result = runner.invoke(
        app=cli.app,
        args=["backends", "check", "llamacpp", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert backend.load_called is False


def test_backends_check_stub_load_is_noop(tmp_path, monkeypatch):
    loaded = make_loaded_backends()

    def fake_load(config=None):
        return loaded

    monkeypatch.setattr(cli, "load_backends", fake_load)

    result = runner.invoke(
        app=cli.app,
        args=[
            "backends",
            "check",
            "stub",
            "--load",
            "--log-file",
            str(tmp_path / "aodev.log"),
        ],
    )

    assert result.exit_code == 0
    assert result.stdout == ""


def test_hf_cache_list_empty(tmp_path, monkeypatch):
    """Empty HF cache lists with informational message."""
    monkeypatch.setattr(cli.hf_cache, "list_cache", lambda cache_dir=None: [])

    result = runner.invoke(
        app=cli.app,
        args=["hf", "cache", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert "Models:" in result.stderr
    assert "(empty)" in result.stderr


def test_hf_cache_list_with_models(tmp_path, monkeypatch):
    """List cached models with model ID, path, and size."""
    from aodev_server.hf_cache import CachedModel

    models = [
        CachedModel(
            model_id="meta-llama/Llama-2-7b-chat-hf",
            path="/cache/models--meta-llama--Llama-2-7b-chat-hf",
            size_bytes=1024,
        ),
        CachedModel(
            model_id="mistralai/Mistral-7B-v0.1",
            path="/cache/models--mistralai--Mistral-7B-v0.1",
            size_bytes=2048,
        ),
    ]
    monkeypatch.setattr(cli.hf_cache, "list_cache", lambda cache_dir=None: models)

    result = runner.invoke(
        app=cli.app,
        args=["hf", "cache", "list", "--log-file", str(tmp_path / "aodev.log")],
    )

    assert result.exit_code == 0
    assert result.stdout == ""
    assert "meta-llama/Llama-2-7b-chat-hf" in result.stderr
    assert "mistralai/Mistral-7B-v0.1" in result.stderr
    assert "1.0 KB" in result.stderr
    assert "2.0 KB" in result.stderr
