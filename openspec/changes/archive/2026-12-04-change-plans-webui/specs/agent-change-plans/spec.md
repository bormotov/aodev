# Spec Delta

## ADDED Requirements

### Requirement: Review detail exposes structured proposal items

Implementations supporting enhanced review SHALL advertise `change-plan-review` alongside `change-plans`. Plan detail and successful decision responses SHALL include an additive structured projection of the immutable proposal in proposal order, keyed by the same item keys as application outcomes. The existing plain-text summary SHALL remain available.

#### Scenario: A reviewer inspects a linked setup
- **WHEN** a reviewer fetches detail for a plan containing workspaces, projects, agents and Skills
- **THEN** each proposed item has a key, kind, name and its reviewable fields, including applicable scope and relative directories
- **AND** agent items include backend, explicit model or backend-default selection, system prompt, and Skill references
- **AND** Skill items include description and body
- **AND** references distinguish items in this plan, existing resource IDs and qualified Skill references
- **AND** the projection excludes credentials, raw provider diagnostics and absolute host target paths

### Requirement: Pending details preview current target conflicts

For enhanced review, a pending detail read SHALL report an advisory conflict assessment for each item using the server's current creation target rules. The read SHALL have no creation, approval, or journaling side effects. Application SHALL recheck current state independently of the preview.

#### Scenario: A target already exists before review
- **WHEN** a supported name or destination check finds an existing target whose conflict can be disclosed to the reviewer
- **THEN** detail marks the item as a conflict with a safe reason and marks its direct and transitive dependents as expected to skip
- **AND** an explicit reference to an eligible existing resource does not itself count as a conflict

#### Scenario: The reviewer cannot inspect a target
- **WHEN** a check would require inspecting or disclosing foreign resources, or current state cannot be checked safely
- **THEN** the assessment indicates that the check is unavailable for that item without exposing the foreign resource or its state
- **AND** the result for a restricted check does not vary with the existence of a foreign resource

#### Scenario: An eligible target has no detected conflict
- **WHEN** the supported checks find no conflict for an item
- **THEN** the assessment reports no conflict detected at review time

#### Scenario: A collision appears after preview
- **WHEN** the reviewer applies a plan after a target becomes occupied
- **THEN** application records the actual conflict and applicable dependency skips under the existing decision contract

### Requirement: Enhanced session history includes every plan status

With `change-plan-review`, `GET /v1/sessions/{session_id}/change-plans` SHALL accept `status=all` to return the viewer's plans in every lifecycle state. The request SHALL use the existing reviewer, session, filter binding and ordering rules for cursors. Existing list defaults, filters and overall applied audit behavior SHALL remain unchanged.

#### Scenario: A reviewer returns to a session with previous decisions
- **WHEN** the reviewer pages through the session's `status=all` list
- **THEN** their pending, applying, declined and applied plans are discoverable
- **AND** a cursor for `status=all` cannot be used with another status, session or reviewer
