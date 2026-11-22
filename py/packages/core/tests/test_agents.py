from dataclasses import replace

from aodev_core.domain import Agent, AgentConfig


def test_agent_snapshot_is_independent_of_later_settings() -> None:
    agent = Agent(
        id="agent",
        name="Original",
        backend_id="first",
        system_prompt="Original instructions",
        max_steps=3,
        project_label="project",
    )
    snapshot = agent.snapshot(default_model="first-model")
    edited = replace(agent, name="Edited", backend_id="second", model="second-model")

    assert snapshot == AgentConfig(
        id="agent",
        name="Original",
        backend_id="first",
        system_prompt="Original instructions",
        max_steps=3,
        model="first-model",
    )
    assert edited.snapshot(default_model="ignored").model == "second-model"
    assert AgentConfig(id="legacy", name="Legacy").model is None


def test_snapshot_derives_turn_overrides_without_changing_identity_or_instructions() -> None:
    snapshot = AgentConfig(
        id="agent", name="Name", system_prompt="Instructions", backend_id="one", model="one-model"
    )

    assert snapshot.for_turn() == snapshot
    assert snapshot.for_turn(max_steps=2) == replace(snapshot, max_steps=2)
    assert snapshot.for_turn(backend_id="one", backend_model="different") == snapshot
    overridden = snapshot.for_turn(backend_id="two", max_steps=2, backend_model="two-model")
    assert overridden == replace(snapshot, backend_id="two", max_steps=2, model="two-model")
    assert snapshot.for_turn(backend_id="two").model is None
    assert snapshot.model == "one-model"
