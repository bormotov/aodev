# Design

## Context

The Python server already resolves turns from a durable Agent and the stored session's project. `projects.py` derives the known workspace roots from host configuration, and project registration requires an existing directory under one of those roots. SQLite already checks project, agent, and managed Skill name conflicts within write transactions. The bearer-authenticated server represents the user with a stable local human author. The interaction flow already uses that author to bind a human action to a turn.

## Goals / Non-Goals

Keep proposal submission inside the model's turn and approval inside a trusted human-facing application service. Give later clients a stable plan ID, a structured read projection, and auditable item results. HTTP routes, client controls, and user edits to pending plans belong to follow-up work.

## Decisions

### Use a typed create plan and a dedicated approval service

Use a bounded tagged union with a unique plan-local key on each item. The initial limit is 64 items and 256 KiB of serialized input. Workspace items carry a name and a relative directory. Projects carry a name, workspace reference, and a relative directory when requested. Agents carry a name, backend ID, optional exact model, system prompt, scope, and ordered Skill references. Managed global Skills carry a name, description, and body. The system allocates opaque resource IDs. References to existing resources use stable IDs or qualified Skill references, while new items use plan-local keys. Directed prerequisites come from those references. Existing workspaces and Skills can be referenced without becoming creation targets.

Expose `submit_change_plan` through regular turn composition. Resolve the Agent, session, turn, and reviewer from trusted runtime context. Reuse the human author binding behind the interaction flow. The submit tool completes normally, and the pending plan remains available for later review. Provide internal operations to read the session's plans and approve a stored ID under the same trusted reviewer identity. The review projection deterministically renders the immutable payload as inert structured data, with the full prompt and Skill text available under their size bounds. Use an ordinary tool result for a compact acknowledgment or field diagnostics. Approval has a dedicated entry point with no tool registration and no connection to `ask_user` answers.

Validate shape, bounds, duplicate targets, references, permissions, and directories before storing a plan. Reuse the configured binding and exact catalog matching rules in Agent creation without calling the HTTP handler or generating inference. Resolve refs under the current context and pin stable resource identities. At approval, revalidate mutable conditions per item and fail closed if a reference disappears, becomes ineligible, or changes identity. Existing resource collisions belong to item outcomes, including collisions already visible during review. Show any such known conflicts in the summary and check again during application.

Use the credential redaction rules as a detection baseline for text and URL-shaped values. Report only stable diagnostic codes and field paths on rejection. The loop currently persists raw assistant tool arguments before dispatch, so scrub the submit tool's stored and emitted history representation before it reaches that boundary. Validate against the in-memory arguments and keep a safe plan ID and outcome in the durable tool record. Cover resumed, cancelled, and interrupted turn paths, and keep raw plan content out of audit logs and provider diagnostics.

### Derive the creation policy from the existing scope

Add an internal durable opt-in to the Agent and a host-only allowlist of proposer Agent IDs for the broader creation grant. Resolve the live Agent and the stored session project and workspace. A scope mismatch or unavailable workspace grants no workspace usage. The broader grant requires global Agent scope and authorizes new workspaces, global agents, and managed global Skills. A project or agent scoped to a newly created workspace depends on that workspace item. An existing workspace target must match the eligible session workspace even for a global proposer. Use the current workspace and project visibility rules to check disk Skill references. Attach an existing disk Skill only when both the proposing context and the target's scope can use it.

Preserve an internal authority ceiling for plan-created Agents. Capture the proposed scope and permitted capabilities on submission, intersect them with current proposer authority at application, and enforce the persisted ceiling at turn composition and invocation. The initial plan schema provisions ordinary inference and explicitly selected Skills. New Agents can use the ordinary Skill-loading path when both their own backend and the proposer's authority permit it. Plan-created records receive no tool grants for filesystem access, integrations, memory operations, user-input actions, plan submission, or system information. Apply the guard to core-generated tools as well as tools from server composition, including resume paths. Contextual reads remain subject to the target's approved scope and normal session visibility. Capabilities introduced after a plan is applied require an explicit policy decision before they can enter the ceiling.

Reuse qualified Skill attachment resolution and managed Skill creation. Check for collisions that would make a new global Skill change an existing agent's effective legacy attachment, including an unresolved legacy selector for the same name, before publishing the Skill. Keep links on the new agent or project records. General CRUD keeps its current scope and naming behavior.

### Register workspaces separately from host configuration

Store workspace IDs, names, host-relative roots, and the approved parent and directory identities in SQLite. Resolve these rows alongside configured workspace roots in the internal workspace lookup used by project registration and turn context. Retain configured workspace IDs and default selection. A plan-created workspace becomes available to internal lookup as soon as registration commits and remains registered after restart. Moving or disabling the configured parent makes affected roots unavailable. Plan creation leaves the managed TOML, configured tool root, and active workspace selection alone.

Use descriptor-relative directory traversal with no-follow opens, modeled on the workspace helpers. Check the host-selected parent, the workspace identity, strict descendant paths, and destination availability at validation and application. Treat any existing target directory as a conflict. Reuse safe existing ancestors and journal any new intermediate directories created under the root. Publish each new directory exclusively from a staged sibling and preserve its recorded identity across recovery. Use a platform-supported no-replace directory move on Linux and macOS and fail the operation safely when the filesystem cannot support it. A parent that the operator cannot trust to remain stable is ineligible for plan-driven creation.

### Record approval and commit items independently

Use SQLite tables for the immutable plan, approval, and item journal. Atomically claim approval for one reviewer and plan. Serialize live application and recovery for that claim. Store final item records in plan order, even when execution follows prerequisite order. Reuse the store's transaction-scoped insert and conflict checks so a database-only item and its success journal entry commit together. Use explicit statuses for created, conflict, failed, and skipped dependency. Keep stable resource IDs for new items and never fall back to a conflicting target as a dependency.

The database and filesystem commit separately. Journal directory intent and staged identity before exclusive publication. A durable publication followed by a lost database commit can be recognized by that identity under the same approved root. Recover the item under the original approval, revalidating authority before any new effect. If recovery cannot safely establish ownership or finish registration, finalize the item with a failure and report any known residual directory or uncertain effect. Preserve existing entries during recovery. A terminal item stays terminal when approval is repeated. Once all items have outcomes, persist the completion time and return the same report on subsequent approvals.

## Risks / Trade-offs

- A conflict can prevent a dependency chain from being created. Independent items still run, and the report identifies the blocking item for each skipped addition.
- A model catalog can be unavailable during validation or approval. A configured binding can be checked locally. Other explicit models require successful catalog verification and fail with a safe item diagnostic when verification is unavailable.
- Approved directory publication can outlive a failed resource registration. Persist and report observed effects so the reviewer can account for remaining directories.

## Migration Plan

Add an additive session database migration for plan and workspace records and the Agent opt-in and authority fields. Default the opt-in and host grant to disabled. Use the existing migration backup process. To roll back, stop the service and restore a verified compatible database backup. Restoring an earlier backup discards later database writes. Review any directories listed in application records that survive the backup restore.
