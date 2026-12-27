# Tasks

## 1. Shared presentation

- [x] 1.1 Introduce reusable final and inline action layouts and the composer-derived gap. Add layout tests for alignment, natural widths, missing actions, primary emphasis and 0.35rem versus 0.7rem spacing.
- [x] 1.2 Audit WebUI buttons, including native buttons and triggers outside forms. Supply meaningful titles and accessible names, update strings and test text, icon, disabled and busy examples plus keyboard hints.
- [x] 1.3 Implement container-based compact presentation. Verify in a browser that icons precede overflow, keyboard access survives resizing and labels return at full width.
- [x] 1.4 Document current module responsibilities, component selection and placement in docs/web-ui.md, action examples in docs/ui-guidelines.md and concise reuse guidance in web/AGENTS.md. Check examples against actual exports and regenerate indexed docs.

## 2. Resource editors and confirmations

- [x] 2.1 Update shared confirmation and Memory deletion. Check irreversible actions for missing confirmations. Test danger fill, initial Cancel focus, Escape, explicit confirmation, pending and error paths, impact previews and focus restoration.
- [x] 2.2 Migrate Agents, Roles and Skills actions including creation triggers. Remove duplicate Skills deletion. Test ordering, single triggers, narrow Roles actions and unchanged disabled conditions.
- [x] 2.3 Bring project deletion into the editor row and align board create/edit actions. Test Save, Delete and Cancel order, single submission and focus after deletion.
- [x] 2.4 Align backend dialogs, integration forms and Skill installation actions. Test primary first, cancellation last, and local actions independent of submit.
- [x] 2.5 Review remaining forms and dialogs, including connection and scenario inputs. Migrate applicable groups and verify representative single-action and opt-out layouts. Remove obsolete styles only after checking remaining callers.

## 3. Participant controls

- [x] 3.1 Align New Chat participant actions and final creation separately. Test that adding or removing draft members preserves other inputs and never creates a chat.
- [x] 3.2 Separate Board Run participant controls from Run and Cancel. Test membership bounds, holder rules and right alignment in narrow and wide panel fixtures.

## 4. Conversation actions

- [x] 4.1 Share paired submission presentation within chat. Test ordinary commands, literal branching, capability gates, icon titles, keyboard hints and stable composer geometry.
- [x] 4.2 Replace the QuestionFormCard switch with direct actions. Update unit and user-input browser tests for validation, implicit submission, explicit keyboard branching, Dismiss, pending exclusion, retry identity, source preservation and absent branching.
- [x] 4.3 Align Ideas, Review and Debate Stop icons. Test each cancellation target and verify the distinct group Stop all control and existing composer replacement behavior.
- [x] 4.4 Replace obsolete switch guidance in web/AGENTS.md and relevant docs. Check references to New session for stale instructions, regenerate with just docs-memory and run just docs-memory-check.

## 5. Integration checks

- [x] 5.1 Run just web-lint, just web-test, just web-gen-check and just web-e2e from the repository root and resolve regressions.
- [x] 5.2 Run just web-shots and inspect light and dark captures at standard and narrow widths. Verify uniform spacing, contrast, no clipped or wrapped actions and clear separation of local and final controls.
