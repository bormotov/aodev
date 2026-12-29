# Design

## Context

The session database is at version 50. Since version 45, project_board_results has stored one JSON document per (project_id, card_id, launch_id), with a required historical session_id. Ideas builds its payload in the server runtime, Review uses build_review_result in core, and Debate uses the store's debate codec. All three insert into the same table from separate paths in sqlite.py. The existing core ScenarioResult carries ranked Ideas options. The HTTP ProjectBoardResult representation requires Ideas-shaped arrays even for Review and Debate.

Only the SQLite implementation currently exposes these result reads. The existing scenario-runs and project-kanban-board requirements remain the behavioral baseline. The session-storage delta captures the common persistence guarantees.

## Goals / Non-Goals

Give completed work a stable card-owned identity with a common publication boundary. Keep launch-specific processing, public projections, result reuse and admission snapshots compatible. Leave the next change free to add text-only work without manufacturing sessions. This change creates no new result kinds, history entries, endpoints, capabilities, tools or UI.

## Decisions

### Compose a common record and optional origin

Use a frozen, store-independent BoardResult with an optional BoardResultSource holding the launch and historical session IDs. Reuse the existing author representation when available. Keep scenario payload validation close to the builders. Extending the existing ranked-option ScenarioResult would require unrelated scenarios to supply Ideas fields.

| Component | Stored meaning |
| --- | --- |
| id, project_id, card_id | Stable identity and authoritative ownership from the accepted run |
| created_at, kind | Original publication instant and internal scenario discriminator |
| author, summary | Optional actual author and concise text. Leave absent when unknown |
| document | Immutable scenario-specific content, with original serialized form retained for reads and attachment |
| source | Optional in the base model. Mandatory and complete for every scenario publisher |

Require at least one meaningful representation, structured document or nonblank summary. Validate new scenario records against their launch kind and scope. Preserve participant attribution inside the payload. A taker, Review holder or last responding agent cannot stand in for an unknown result author. No model call or inferred summary is needed.

### Preserve one physical table and the card as owner

Rebuild project_board_results with its existing name and key columns. Keep the global ID, unique project/result pair, unique project/card/launch tuple and project time index. Add a direct (project_id, card_id) foreign key to project_board_cards with ownership cascade. Keep the composite launch reference and lifecycle for scenario rows. Keep session_id as historical data without a live session foreign key.

Store an explicit internal kind and nullable author and summary. Allow an absent source only as a complete pair of nulls. Require a valid document and source for Ideas, Review and Debate. Retain JSON validity checks and enforce nonempty content. Use explicit null checks so SQLite's treatment of unknown CHECK expressions cannot admit half a source. A future textual kind can use the same base record. Do not enable creating it here.

A second documents table would introduce joins and extra orphan cleanup for every existing read. A shared insert helper alone would leave the mandatory launch and session constraint in place.

### One persistence path inside the caller's transaction

Route the three existing publishers through a single record builder and a connection-bound insert operation. Keep SQL and transaction management in the store. Prepare common metadata once and retain each scenario's document shape. Do not open an independent transaction, commit early or emit an extra board event from the helper.

| Producer | Preserve at its existing boundary |
| --- | --- |
| Ideas | Publication phase check, ranked options, failures, unscored IDs, first-turn cleanup and legacy kind omission |
| Review | Round and holder validation, final draft, thread decisions, unresolved disagreements and accepted risks |
| Debate | Final batch settlement, stop reason, participant history, withdrawals, survivors and publication inside the terminal transition |

The enclosing operation checks current phase, handles cancellation, commits status, turn cleanup and board notification as before. A rejected late publication must have no effect. Constraint failure rolls the transaction back. Keep existing producer entry points where their signatures encode different workflow checks.

### Separate stored metadata from v1 projections

Use a shared project-scoped reader for list metadata, document detail and attachment selection. Keep list queries lightweight. Preserve created_at descending then id descending. Continue omitting kind for legacy untagged Ideas on both list and detail. Keep existing optional title behavior and required options, failures and unscored_option_ids arrays. Never serialize the base record directly as a v1 response.

Keep the exact stored document as the attachment source. Existing input_snapshot_json values, request digests, turn input and session transcripts remain unchanged. Run progress and history still resolve by the full project/card/launch key. New internal metadata cannot widen the set of v1 attachable results. No generated contract or client changes are expected.

## Risks / Trade-offs

- Historical JSON may identify a pre-migration card. Use canonical relational ownership for lookup while leaving the document and copied snapshots untouched.
- Duplicate publication or cancellation can arrive mid-write. Exercise races and fault injection at the common insert boundary and each terminal transition.
- Older upgrade fixtures build pre-current schemas. Keep their original layouts and generation paths or seed equivalent genuine legacy databases. Updating a fixture to the latest shape would hide migration regressions.
- Raw result documents can contain sensitive project data. Report identifiers and failed invariants without logging content.

## Migration Plan

1. Allocate the next session version, currently 51, after task-session-links. Retain the ordered chain, including the version 50 canonical card remap. Follow the verified WAL-consistent backup protocol for the starting version. Never overwrite an existing backup.
2. Create the replacement table and copy all rows in the migration transaction. Preserve IDs, ownership, launch and session references, created_at and document_json verbatim. Derive internal kind from the stored document, treating absent kind as Ideas. Leave unknown author and summary null. Do not use the card's current type. Validate unexpected kinds and broken references before committing, failing safely without dropping data.
3. Verify row counts, ID sets, exact document content, scope, uniqueness, foreign keys and ordering indexes. Swap the table and advance user_version only as part of the successful transaction. Preserve all run snapshots and history including unavailable chats.
4. Test fresh initialization, populated version 50, multi-step upgrades from earlier scenario schemas, reopen, failed migration retry, backup verification and newer-schema refusal on disposable files. Run the existing Ideas, Review and Debate HTTP fixtures against a capable server.
5. Document recovery in docs/storage-migrations.md. For rollback stop the service and restore the verified original-version backup with matching older code. Restoration discards later writes to the session database. The memory database and external effects are unaffected.

## Handoff to task-result-history

The next change can introduce a text result type, explicit work attempts and ordering of summaries supplied to subsequent work. It owns the policy for human and agent summaries, repeated Take and Run, and whether a scenario contributes a summary alongside its document. No placeholder attempts or synthetic chat records are created during this refactor.
