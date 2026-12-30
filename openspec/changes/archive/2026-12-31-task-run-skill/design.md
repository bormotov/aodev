# Design

## Context

Both board views use BoardRunForm. Ordinary launches accept one agent with ordered session roles or a group. The server captures the v2 brief at admission. The contextual Skill catalog describes definitions eligible for attachment. Actual turn resolution also applies agent and session roles, exclusions and project scope. The model already sees available Skill IDs and can request load_skill.

## Goals / Non-Goals

Let a user request one already attached Skill in a single-agent opening message. Keep all later turns governed by normal session behavior. Preserve literal task text and separate history snapshots, dependencies and references. No automatic loading, command dispatch, extra grants, permanent selection, session pinning, scenario changes or new workflow engine.

## Decisions

### Resolve effective choices on the server

Expose listProjectBoardRunSkills as a read under the enabled project's v1 board. Require agent_id and accept ordered repeated session_role_ids query keys using the same membership validation as Run. Return an items array of lightweight summaries. Include each resolvable effective attachment once by canonical qualified reference, including enabled built-ins where attached. Preserve normal role precedence, project scope, explicit exclusions and loadability. Exclude merely visible definitions and automatic guides without an attachment.

Share the runtime resolution logic for the prospective single membership with admission. A catalog intersection implemented in the browser could show disabled definitions or miss role grants. Do not create temporary sessions or run inference for discovery.

### Negotiate a v2-only addition

The existing v1 and v2 Run operations share ProjectBoardCardRunCreate. Split the v2 input schema before adding optional non-null skill_ref on its ordinary single-agent branch. Preserve strict unknown-field rejection, unchanged v1 shapes and retired-route behavior. Use the existing Skill reference syntax. Only the server supplies skill_name. Omit both fields from plain run responses.

Authorize access and compare launch input against existing receipts before mutable Skill resolution. Include the canonical requested reference or absence in replay equality. Preserve legacy fingerprints for absent selections. Resolve fresh choices again in the project with confirmed roles and recheck mutable state at admission. Reject stale choices without fallback. Serialize competing receipts under the existing launch key. Reuse ordinary type, dependency, roster and description validation.

### One message at admission

Format a short plain-text request using the resolved display name as a quoted value. Include the exact runtime skill_id when names collide, since load_skill accepts a listed ID or unique name. Encode quotes and control characters in metadata. Use the original description verbatim after a blank line. For example

    Use the Skill "openspec-explore" for this task.

    Investigate whether these two tasks can run in parallel.

Construct the text once from the admitted brief in shared domain logic used by SQLite admission. Persist and deliver that same user message through the existing literal flow. Preserve the unprefixed card description, title, own-result snapshot and relation references. No automatic tool call or separate hidden message. Later turns, restart and compaction use ordinary conversation history. User and agent can switch Skills freely.

### Remember the request on the launch

Persist the pair skill_ref and skill_name on the durable run alongside its existing identity. Return the pair in admission, history and linked card results by project, card and launch ID, including worker-backed ordinary results without a scenario document. Avoid deriving intent from a transcript, current agent settings, most recent run or tool trace. Use a scoped join or equivalent batched lookup. Keep actual tool activity in the existing transcript. No live foreign key to a Skill definition.

### Shared dialog and history

Use one searchable optional picker, default None on every new launch. Show the selected description and disambiguate names by origin and reference. Query only when supported and eligible. Key results by server, workspace, project, agent and ordered role selection. Discard stale responses. Clear on agent change or transition to group or scenario. On role edits retain a selection only after validation. Explain a lost choice and require explicit reselection or None. Never silently drop a user's request on retry. Reuse the launch ID for unchanged network retries and generate a new one for edited input.

Use the localized label “Requested Skill” beside the historical name and expose the reference for disambiguation. Existing controls, role assignments and labels stay unchanged without a selection.

## Risks / Trade-offs

- An agent may ignore the request. History records intent only and the user can inspect actual calls.
- Availability can change between lookup and submission. Recheck on admission and keep the dialog editable on conflict. No promise of runtime pinning after admission.
- Role and catalog differences can produce misleading choices. Compare resolver results with real turn availability in tests, including duplicate names and explicit exclusions.

## Migration Plan

Use the next ordered session database migration (53 to 54 if still current) for the nullable pair. Treat old launches and receipts as unselected without scanning messages. Leave memory storage unchanged. Verify backup, populated upgrade, reopen, failure recovery and refusal of newer versions. Roll out capability support before enabling client selection. Roll back with the service stopped by restoring the verified original backup and matching code, documenting loss of subsequent writes.
