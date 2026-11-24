# Spec Delta

## ADDED Requirements

### Requirement: The Skills screen installs from a link with a review step

The Skills screen SHALL show an Install from link action when the server advertises `skill-installation`. It SHALL let the user enter a link and choose an available target. Review SHALL present the Skill name, description, full body, destination, source and commit, file paths, skip warnings, and any replacements. It SHALL offer a distinct Install or Replace action when allowed, and Cancel.

#### Scenario: Preview and install
- **WHEN** a user previews and confirms an install
- **THEN** the UI shows the committed result and refreshes the relevant Skill list and agent choices
- **AND** provenance is visible for installed entries

#### Scenario: Confirm or cancel a conflict
- **WHEN** a name conflict is shown
- **THEN** a replaceable conflict names the existing Skill and shows affected paths before offering Replace or Cancel
- **AND** an ambiguous or otherwise nonreplaceable conflict lists the problem and permits cancellation
- **AND** closing or cancelling the review never sends confirmation

### Requirement: Skill review is safe and recoverable

The install flow SHALL use existing keyboard, focus, auth recovery and safe Markdown behavior. Pending requests SHALL prevent duplicate submissions. Recoverable failures SHALL preserve the entered link and target. A stale preview SHALL require a new review.

#### Scenario: Unsupported server
- **WHEN** the connected server lacks the installation capability
- **THEN** the install action is hidden and the UI makes no installation requests

#### Scenario: A reviewed source contains active markup
- **WHEN** the preview contains raw HTML, remote images, or unsafe links
- **THEN** the preview follows the existing safe Markdown policy and does not execute content or fetch remote images

#### Scenario: Preview or confirmation fails
- **WHEN** the server reports malformed input, fetch failure, or an expired or stale review
- **THEN** the UI shows the problem, preserves the link and selected target, and lets the user correct or refresh the preview before confirming again
