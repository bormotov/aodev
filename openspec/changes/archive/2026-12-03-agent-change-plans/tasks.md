# Tasks

## 1. Plan records and validation

- [x] 1.1 Define the bounded create-item schema, references, diagnostics, and review projection. Test each item kind, case-sensitive references, invalid and duplicate targets, rejected security fields and recognized secrets, and inert rendering of prompt and Skill text.
- [x] 1.2 Add durable workspace, plan, approval, and item-journal records and persist the internal Agent opt-in and capability ceiling. Test legacy migration, backup and reopen, immutable payloads, and default-off behavior.
- [x] 1.3 Wire the host-only grant and workspace parent into configuration and the internal workspace lookup. Document the two settings and test default, precedence, revocation, and immediate and post-restart lookup of durably registered roots.
- [x] 1.4 Implement submission validation against the current Agent and eligible session workspace, Skill visibility, known roots, and exact backend and model references. Test every grant boundary, missing or foreign refs, workspace and project containment, and unavailable model catalogs.

## 2. Turn submission and human review

- [x] 2.1 Wire the submit tool into eligible regular server turns and bind it to the persisted session, turn, Agent, and reviewer. Test disabled, ephemeral-store, non-interactive, CLI and conformance paths, cancellation, sanitized tool history and replay, and pending persistence without resource creation.
- [x] 2.2 Expose internal read and approve operations tied to the human reviewer and exact plan ID. Test restart during review, foreign or synthetic identities, attempts to substitute items, and the inability to approve through an Agent tool, message, or `ask_user` answer.
- [x] 2.3 Enforce the stored ceiling on all execution paths for plan-created Agents, including resume. Test default and native tool composition, privilege changes after restart, and use of eligible explicit Skill attachments.

## 3. Additive application and recovery

- [x] 3.1 Implement prerequisite-ordered item application using existing duplicate checks and transactional writes with the journal. Test independent successes, existing targets known at review, concurrent collisions, skipped dependents, revoked authority, immutable existing entities, and unchanged existing legacy Skill resolution.
- [x] 3.2 Implement descriptor-relative directory creation and durable workspace and project registration with an exclusive publication journal. Test strict containment on macOS and Linux, missing parents, root replacement, unsafe links, concurrent directory collisions, and interruption around staging, publication and registration.
- [x] 3.3 Complete approval claiming, recovery, and durable reporting. Test concurrent and repeated approvals, faults across database and filesystem boundaries, terminal failures with recorded residual effects, and stored proposer, approver, and per-item changes.

## 4. Integration checks

- [x] 4.1 Exercise the internal flow with an enabled scripted Agent proposing a new workspace, several projects, a Skill, and scoped agents. Review and approve with the bound human identity, then reopen and repeat approval. Verify stable outcomes, registered resources, and usable Skill links. Run the affected Python test suites, `just api-lint`, and `git diff --check`.
