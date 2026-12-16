# Spec Delta

## ADDED Requirements

### Requirement: Boolean settings share one accessible switch
Across the WebUI, independent on/off settings SHALL use a common horizontal switch with off on the left and on on the right, a programmatic name, switch role, checked state and visible keyboard focus. State SHALL be discernible without color. Existing draft, validation, save, cancel and disabled behavior SHALL remain intact.

#### Scenario: Keyboard operation
- **WHEN** a user focuses an enabled switch and presses Space
- **THEN** it changes exactly once, exposes its new state and retains focus without submitting the form

#### Scenario: Disabled state
- **WHEN** a user activates a disabled switch or its label
- **THEN** no value changes and no save occurs

#### Scenario: Preserve inheritance indicators
- **WHEN** an operator pins an off value in the agent editor
- **THEN** the switch shows off, the override remains distinguishable from focus and the adjacent reset works independently

### Requirement: Selection and document checkboxes remain recognizable
The WebUI SHALL retain checkboxes for multi-selection lists, Markdown task lists and external document checkbox content. Each inherited capability row in the role and agent editors SHALL remain an independent boolean setting.

Boolean values in role and agent inheritance columns SHALL use the shared switch presentation, including read-only parent values. Parent switches SHALL be disabled, and only the final layer SHALL be editable. The interface SHALL label each layer and SHALL NOT render the values as literal `true` or `false` text.

#### Scenario: Render task lists
- **WHEN** content includes checked and unchecked Markdown tasks
- **THEN** they render as disabled checkboxes preserving their original states

#### Scenario: Select multiple items
- **WHEN** a user chooses several members of a checkbox list
- **THEN** checkboxes retain their selection and existing bulk actions

#### Scenario: Inspect inherited switches
- **WHEN** an operator views a role or agent's layered Boolean setting
- **THEN** each parent value is a disabled switch and the final value is an editable switch with its existing reset behavior
- **AND** system defaults, role values and agent values are identified by their column headings
