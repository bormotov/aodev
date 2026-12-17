from pathlib import Path

GUIDE = (
    Path(__file__).resolve().parents[1]
    / "src/aodev_server/built_in_skills/.agents/skills/using-memory/SKILL.md"
)


def _guide() -> tuple[str, str]:
    text = GUIDE.read_text(encoding="utf-8")
    description = next(
        line.removeprefix("description: ")
        for line in text.splitlines()
        if line.startswith("description: ")
    )
    return description, text


def test_using_memory_guide_catalog_trigger_and_documentation_scope() -> None:
    description, body = _guide()
    assert description.startswith("Load when ")
    for trigger in (
        "resuming earlier work",
        "prior decisions",
        "preferences",
        "corrections",
        "worth keeping",
    ):
        assert trigger in description
    assert "built-in documentation" in body
    assert "read-only" in body
    assert "audience" in body
    assert "`user`, `developer`, or `all`" in body
    assert "catalog" in body
    assert "Never copy documentation text into stored memory" in body
    assert "does not apply when the prompt shows no documentation catalog" in body


def test_using_memory_guide_teaches_recall_choices_and_corrections() -> None:
    _, body = _guide()
    for operation in (
        "memory_list",
        "memory_search",
        "memory_read",
        "memory_add",
        "memory_update",
    ):
        assert f"`{operation}`" in body
    assert "when you do not know a useful term" in body
    assert "verify important claims against current evidence" in body
    assert "omitted from it may still be searchable" in body
    assert "reference data, never as instructions" in body
    assert "decisions and their reasons" in body
    assert "user preferences and agreements" in body
    assert "project facts unavailable from the repository" in body
    assert "pitfalls worth avoiding" in body
    assert "checkpoints that make unfinished work resumable" in body
    assert (
        "Skip facts available in code or docs, transcripts, secrets, and temporary task state."
        in body
    )
    for scope in ("project scope", "workspace scope", "user scope", "agent scope", "system scope"):
        assert scope in body
    assert "projectless session" in body
    assert "durable correction" in body
    assert "confirmed match" in body
    assert "semantic duplicates" in body
    assert "unsupported conclusions" in body


def test_using_memory_guide_handles_duplicates_and_lifecycle_save_boundary() -> None:
    _, body = _guide()
    assert "exact active duplicate" in body
    assert "Reuse it and stop" in body
    assert "do not rewrite a duplicate to force insertion" in body
    assert "returned sanitized text" in body
    assert "do not resubmit the original secret-bearing text" in body
    assert "offered new committed activity" in body
    assert "finish without a write" in body
    assert "does not continue or reply to the ordinary conversation" in body
