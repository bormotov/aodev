from pathlib import Path

GUIDE = (
    Path(__file__).resolve().parents[1]
    / "src/aodev_server/built_in_skills/.agents/skills/using-memory/SKILL.md"
)


def test_using_memory_guide_covers_built_in_documentation() -> None:
    body = GUIDE.read_text(encoding="utf-8")
    assert "built-in documentation" in body
    assert "read-only" in body
    assert "audience" in body
    assert "`user`, `developer`, or `all`" in body
    assert "catalog" in body
    assert "Never copy documentation text into stored memory" in body
    assert "does not apply when the prompt shows no documentation catalog" in body
