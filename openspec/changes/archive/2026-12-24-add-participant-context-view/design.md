# Design

## Context

Python core splits history conversion between `project_session_messages`, `AgentLoop._project_history` and `_build_prompt`. The loop appends fresh results between requests and reloads history on native retry. Compaction independently reads raw messages, summarizes user and assistant text and compares UTF-8 sizes plus fixed overhead. Token usage comes from provider responses. Session validates exactly one user and one agent.

## Goals / Non-Goals

Keep one pure history conversion in core and preserve the established request bytes for existing chats. Keep membership validation, execution, memory receipts and provider transport responsibilities in their current layers. See proposal.md for scope.

## Decisions

### Project a log snapshot at request time

Introduce `view(log, participant)` in core. The immutable log input carries ordered messages, optional committed compaction and the extent loaded as historical at turn start or reload. Pass the acting session membership separately. This allows synthetic logs with two agents without constructing an invalid Session. Projecting at load time alone would miss fresh calls and changes to the set of speakers.

Keep raw messages for execution, resume, append counts and retry. At each request, resolve the committed boundary against original IDs, retain the escaped summary once and project the suffix. Preserve full-history fallback for a missing boundary. Apply existing skill and system-information placeholders only to historical results. Leave prefix assembly, digest lifetime, tools, affinity and cache settings unchanged. Replace independent history conversions with this path.

### Resolve responsibility before removing metadata

Use participant IDs for ownership, since tool authors identify executors and agent definitions can be shared. Preserve legacy unassigned records under existing role rules, including automated and cross-session input. Collect distinct visible incoming local speakers over the active history before rendering. Use visible text parts even alongside calls. Drop foreign private-only records before counting speakers. Use a stable escaped author prefix derived from producer kind and ID, disambiguated by membership if necessary. Strip structural attribution including nested call metadata and omit reasoning as today.

### Keep tool exchanges intact

Match results to the invoking participant and call ID within the batch. Emit matched results in call order directly after the assistant request, then buffered incoming text in original order. Drop unmatched records from replay while preserving visible text. Pending execution still uses raw records. Keep valid existing sequences unchanged. Group adjacent incoming contributions with line breaks where role alternation requires it, retaining each label. Provider adapters serialize the resulting roles using existing mappings. They never infer ownership.

### Preserve source positions through compaction

Return immutable model messages with separate source spans for internal consumers. Choose complete exchange boundaries on the original log, since an incoming agent reply must not create a new human exchange. Use the view for summary excerpts and measure the current and proposed views with the existing byte heuristic. Keep spans out of provider payloads. Preserve original positions for memory coverage, redaction, storage checks and boundary commits. Retain the existing single summary and no-op rules. No extra tokenizer is needed. Any prompt token calculation consumes the assembled request and reported usage passes through unchanged.

## Risks / Trade-offs

- Historical placeholders can change byte comparisons near the reduction threshold → retain existing single-agent sizing weights for substituted results as internal view metadata and test borderline outcomes. Exclude hidden foreign records entirely.
- Filtering can lose linkage or reveal private text through summaries → exercise mixed text and calls, interleaving, duplicate IDs across agents and repeated compaction using unique private markers.
- Rendering a second author changes earlier labels → scope labels to the active view and verify unchanged serialized prefixes in existing sessions.

## Migration Plan

Ship as a core change behind existing callers. No data rewrite is needed. Reverting the caller and projection changes restores the prior path with the same stored log and summary format.
