# Tasks

## 1. Contract and HTTP coverage

- [x] 1.1 Use the API contract workflow to specify group-chat-mentions, group_mentions, Session eligibility, per-message metadata and validation in api/openapi.yaml and related schemas. Verify with just api-lint.
- [x] 1.2 Extend test_multi_agent_chats.py with capability-gated creation, legacy compatibility, both send paths, typed parts, invalid IDs, busy rejection, ordering, default restoration and reload cases. Verify collection and expected failures against a server advertising the feature before implementation.
- [x] 1.3 Document opt-in and literal fallback in docs/sessions.md. Check examples against request schemas and include a typo alongside a known mention.

## 2. Membership and persistence

- [x] 2.1 Implement core eligibility and mention recognition. Unit test reserved names, Unicode folding, punctuation, email boundaries, unknown names, repeats, @all, @user and independent text parts.
- [x] 2.2 Add roster snapshots and optional message metadata to domain and both stores using the database migration workflow. Verify backup, upgrade, reopen, unchanged incompatible groups and absence of retroactive attention flags in migration tests.
- [x] 2.3 Separate effective recipients from default updates in atomic group admission. Run shared store tests covering concurrent sends, cancellation, failure and restart with a different saved default.

## 3. Server and model behavior

- [x] 3.1 Update creation, strict input handling, capability reporting and response mappers. Test legacy clients, single-member groups, new validation and persisted attention including partial replies.
- [x] 3.2 Resolve recipients before actor selection in both send paths. Test one stored question, ordered dispatch, unchanged defaults on overrides and no dispatch from agent text, commands, structured answers or automated deliveries.
- [x] 3.3 Inject stable per-reader instructions during prompt assembly. Compare captured prompts across continuations, role edits and reloads. Verify all conduct rules, independent live grants and identical legacy input.
- [x] 3.4 Project audiences in participant_context and compaction after peer filtering. Test old unknown audiences, same-question isolation, subsequent visibility, tool linkage and estimates in core and inference tests.
- [x] 3.5 Document stable roster labels, current permissions and attention semantics in session docs. Verify the documented sequence using the conformance workflow with just conformance-py and the group capability enabled.

## 4. WebUI

- [x] 4.1 Regenerate the API client types and gate creation and send fields on capability and eligibility. Test name validation, older servers, draft preservation and unchanged selection after an override in Chat tests.
- [x] 4.2 Implement keyboard and pointer completion, caret replacement and safe highlighting. Test Escape, Unicode, mixed unknown tokens and streamed token boundaries against the contract examples.
- [x] 4.3 Add accessible attention marks and document completion in session docs. Verify with browser tests on narrow and wide screens through streaming, reload and the next unmentioned send.

## 5. Integration checks

- [x] 5.1 Run just py-lint, just py-test, just api-lint and just conformance-py. Confirm group tests execute and single-agent regressions pass.
- [x] 5.2 Run just web-lint, just web-test, just web-gen-check and just web-e2e. Refresh indexed documentation with just docs-memory and verify with just docs-memory-check.
