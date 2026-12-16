# Design

## Context

Apply after add-agent-roles introduces the shared control. Checkboxes appear in forms, chat, Markdown and document renderers. A mechanical replacement would change the meaning of selection lists.

## Goals / Non-Goals

Unify independent boolean settings while preserving data flow and keyboard behavior. Exclude document rendering, list membership, new persistence rules and any global input CSS override.

## Decisions

- Audit each use by meaning, including project forms, system configuration, backend setup, memory, chat and OpenSpec views. Classify list selections, one-off actions and document content separately.
- Reuse the controlled switch from the layered editors. Prefer a labelled native checkbox with switch semantics, checked binding and scoped track styles. Native keyboard activation avoids duplicate handlers. Keep the focus indicator distinct from the persistent pin outline and preserve high-contrast and reduced-motion behavior.
- Leave labels, hints, validation, dirty state and commit timing with the form. Keep Reset a sibling button outside the activating label. Avoid a second local state that can drift after cancel or refresh.

## Risks / Trade-offs

- A long label can squeeze the control. Reserve track width and allow text to wrap at narrow widths.
- Changing accessible roles can break tests. Update semantic queries only for migrated settings and assert exceptions explicitly.

## Migration Plan

Migrate by surface after the role editor is available. Check keyboard, pointer, disabled, validation and persistence behavior per surface. Reverting a surface requires only a UI change.
