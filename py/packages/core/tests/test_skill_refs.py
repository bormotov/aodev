import pytest
from aodev_core.domain import Agent, Skill, SkillContext
from aodev_core.skill_refs import SkillAttachment, SkillRef, managed_skill_paths


@pytest.mark.parametrize(
    ("ref", "path"),
    [
        (SkillRef("Prüfung / ~*%"), "/Pr%C3%BCfung%20%2F%20%7E%2A%25"),
        (SkillRef(".."), "/%2E%2E"),
        (SkillRef("guide", "workspace"), "/workspace/guide"),
        (SkillRef("guide", "workspace", "project"), "/workspace/project/guide"),
        (SkillRef("guide", legacy=True), "/*/guide"),
        (SkillRef("Built in / Guide", built_in=True), "/!/Built%20in%20%2F%20Guide"),
        (SkillRef("guide", managed_id="skill", legacy=True), "/*/guide~skill"),
    ],
)
def test_logical_skill_ref_round_trips(ref: SkillRef, path: str) -> None:
    assert str(ref) == path
    assert SkillRef.parse(path) == ref


def test_built_in_reference_is_attachable_without_scope() -> None:
    ref = SkillRef.parse("/!/guide")
    attachment = SkillAttachment(ref=ref)
    assert ref.built_in
    assert attachment.ref == ref


@pytest.mark.parametrize(
    "path",
    ["guide", "//guide", "/guide/", "/..", "/a%2fb", "/%41", "/%FF", "/%20a", "/w/p/a~id"],
)
def test_skill_ref_rejects_noncanonical_path(path: str) -> None:
    with pytest.raises(ValueError):
        SkillRef.parse(path)


def test_skill_ref_matches_both_opaque_scope_ids() -> None:
    ref = SkillRef.parse("/one/project/guide")
    assert ref.matches_scope(SkillContext("one", "/root", "project", "/root/project"))
    assert not ref.matches_scope(SkillContext("two", "/root", "project", "/root/project"))
    assert not ref.matches_scope(SkillContext("one", "/root", "other", "/root/project"))
    assert not ref.matches_scope(SkillContext("one", "/root"))


def test_duplicate_managed_names_have_distinct_refs() -> None:
    first = Skill("a", "Guide", "", "")
    second = Skill("b", " Guide ", "", "")
    assert managed_skill_paths((first, second)) == {"a": "/Guide~a", "b": "/Guide~b"}
    assert managed_skill_paths((first,)) == {"a": "/Guide"}


def test_agent_attachments_have_an_ordered_managed_projection() -> None:
    legacy = Agent("agent", "Agent", skill_names=("guide",), skill_ids=("old",))
    legacy_name, legacy_managed = legacy.ordered_skill_attachments
    new_managed = SkillAttachment(managed_id="new")
    disk = SkillAttachment(ref=SkillRef.parse("/one/guide"))
    attachments = (new_managed, legacy_name, disk, legacy_managed)
    updated = legacy.with_skill_attachments(attachments)
    assert updated.ordered_skill_attachments == attachments
    assert updated.skill_ids == ("new", "old")
