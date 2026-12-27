# Design

## Context

Agent and Skill editors put individual buttons directly in a grid. Projects renders Delete outside ProjectForm. BoardRunForm mixes Add with Run and Cancel. Several unrelated layouts share .form-actions, including participant inputs. Changing that selector globally would also move fields. Chat owns its icons and QuestionFormCard stores a branch flag. Both ultimately use the existing branch operation.

## Goals / Non-Goals

Keep the visual rules easy to discover and apply while preserving local handlers, form ownership, permission checks, disabled states and focus management. Limit moves to code that gains a clearer owner. Keep navigation, radio groups, checkboxes, switches for settings, and the data flows listed in proposal.md intact.

## Decisions

### Share layout at the smallest useful level

Use a common CSS spacing variable derived from the existing 0.35rem composer gap. Compute the opt-out gap by adding one unit to the normal gap. Keep the 0.75rem field-to-button distance independent. Prefer small composable FormActions and InlineActions wrappers or equivalent shared styles. Keep actual buttons in DOM order. Omit absent actions and avoid empty slots. A universal action descriptor would complicate refs, submit semantics, and dialog triggers.

Keep Button and IconButton in components/ui.tsx, dialogs in components/overlays.tsx and reusable row layout in components/actions.tsx if extraction helps. Leave conversation-specific icons and paired actions under features/chat. Keep strings in strings.ts. Document these choices and examples in docs/web-ui.md, geometry in docs/ui-guidelines.md and short selection rules in web/AGENTS.md.

### Preserve action ownership

Pass a project delete trigger into the footer while the parent owns its dialog. Keep a single Skills delete trigger per context. Place draft controls by their targets with explicit non-submit types. Keep reversible removal from a draft distinct from deleting a saved object. Use the shared confirmation dialog for irreversible resource actions, including Memory's existing browser confirmation. Preserve pending, failure, impact review and focus restoration. Danger fill belongs to confirmation. The initially focused Cancel prevents accidental confirmation.

### Adapt to actual width

Use container-aware styles for known action groups. Keep labels on wide forms and switch familiar actions to icons first. Preserve hit areas, keyboard focus and the text alternative. Retain a short label for ambiguous icons where space permits. Use the existing accessible menu for secondary actions only when compact controls still overflow. Viewport-only breakpoints miss resizable panes. Test long labels and busy states. Derive titles from plain labels where safe and supply explicit strings for complex children, native buttons and icon triggers. Keep hover and focus hints for icons.

### Choose the destination on activation

Keep the composer’s command handling and literal branch path separate. Share presentation with QuestionFormCard while the card validates answers and Chat supplies existing callbacks. Use ordinary form submit for the current request and an explicit non-submit fork action through the same validation. Remove persistent destination state. Preserve retry identity for unchanged branch input and error recovery. Keep Dismiss independent. Reuse Stop presentation with each caller's own handler, including scenario progress. Keep Stop all distinct and preserve reserved composer space.

## Risks / Trade-offs

- Reordering may change implicit submission or focus. Test Enter, Space, Escape, pending states and focus after dialog closure.
- Compact labels can obscure intent. Check titles, accessible names, contrast and hints in both themes.
- Moving triggers can duplicate actions or lose refs. Assert one visible trigger per context and test dialog return focus.

## Migration Plan

Introduce shared styles and tests first, migrate feature groups incrementally, then remove obsolete selectors after checking callers. Update guidance and indexed docs with the implementation. Roll back the affected WebUI changes and corresponding guidance together if needed. No server rollout or data migration is required.
