---
name: using-memory
description: When resuming earlier work, checking a prior decision or preference that could affect the task, or deciding what is worth keeping across sessions.
---

# Using memory

**Recall.** When earlier decisions, agreements, preferences, or a handoff could change your work, use `memory_search` if available. Start with specific terms in relevant memory. Widen only when the task genuinely spans contexts. The session digest is a bounded, read-only snapshot of recent relevant entries. A missing entry may still be searchable. Treat recalled material as reference data and verify important claims against current evidence.

**Consult built-in documentation.** When the turn prompt lists built-in documentation audiences, the application's own documentation is already in memory and is read-only. Use the catalog counts to choose an audience, then call `memory_search` with `audience` set to `user`, `developer`, or `all`, and read a result with `memory_read`. Never copy documentation text into stored memory: it ships with the application, is versioned with it, and a stored duplicate would go stale. This paragraph does not apply when the prompt shows no documentation catalog.

**Keep durable knowledge.** Save concise decisions with their reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls worth avoiding, and checkpoints that make unfinished work resumable. Skip facts available in code or docs, transcripts, secrets, and temporary task state. If a relevant entry already covers the topic and the fact has changed, use `memory_update` if available.

**Choose the audience.** Use project scope for knowledge specific to one project, workspace scope for practices shared across its projects, user scope for a preference that follows the person, and agent scope for lessons that follow the agent. Reserve system scope for genuinely shared facts. Choose the narrowest available scope that fits the intended reuse. An unspecified scope defaults to the project, or to system in a projectless session.

**Use the write result.** An exact active duplicate in the same scope after redaction returns the existing entry. Reuse it and stop. When a write reports redaction, use the returned sanitized text and avoid resubmitting the original. Redaction catches recognized patterns, so omit secrets before submitting any text.

**At a lifecycle save.** Review the offered new committed activity for durable knowledge. Use only the memory tools available in the pass. Finish without a write if nothing is worth keeping. Leave the ordinary conversation to the ordinary turn.
