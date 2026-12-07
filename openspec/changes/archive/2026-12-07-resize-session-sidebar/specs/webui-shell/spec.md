# Spec Delta

## ADDED Requirements

### Requirement: Resize the expanded desktop sidebar
The expanded desktop sidebar SHALL provide a vertical separator that resizes it by pointer dragging or keyboard adjustment. Its width SHALL remain within a bounded minimum and maximum and SHALL persist per browser across reloads. The default width SHALL be 260 CSS pixels, and Home or a double-click SHALL restore it. The separator SHALL not be exposed in the narrow-screen overlay drawer or while the sidebar is collapsed.

#### Scenario: Drag the sidebar wider
- **WHEN** a user drags the separator to the right
- **THEN** the sidebar widens within its maximum bound
- **AND** the chosen width applies to the current layout immediately
- **AND** reloading the page restores that width

#### Scenario: Adjust with the keyboard
- **WHEN** the separator has focus and the user presses ArrowLeft or ArrowRight
- **THEN** the sidebar width decreases or increases by a small step
- **WHEN** the user holds Shift while pressing either arrow
- **THEN** the step is larger

#### Scenario: Restore the default width
- **WHEN** the user presses Home or double-clicks the separator
- **THEN** the sidebar returns to 260 CSS pixels
- **AND** the stored width preference is removed

#### Scenario: Respect the width bounds
- **WHEN** a drag or keyboard adjustment would move the width beyond its minimum or maximum
- **THEN** the sidebar stops at the bound
- **AND** the separator reports the applied width

#### Scenario: Narrow-screen drawer
- **WHEN** the viewport uses the narrow-screen overlay drawer
- **THEN** the resize separator is not shown or operable
- **AND** the drawer keeps its existing overlay width behavior

#### Scenario: Collapsed sidebar
- **WHEN** the desktop sidebar is collapsed
- **THEN** the resize separator is hidden
- **AND** expanding the sidebar restores the remembered width
