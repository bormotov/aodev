# Spec Delta

## ADDED Requirements

### Requirement: Compose a mention
On supporting servers the WebUI SHALL request mentions for new multi-agent groups, prevent invalid names with an explanation and enable mention routing on ordinary sends in eligible chats. Typing @ at a valid boundary SHALL offer matching names and @all, with keyboard and pointer selection. Completion SHALL preserve surrounding text and recipient controls. Ineligible chats and older servers SHALL keep their existing controls and requests.

#### Scenario: Complete a name
- **WHEN** the user chooses Reviewer after typing "Please @Rev check" with Author selected
- **THEN** the draft reads "Please @Reviewer check", Author remains selected and only Reviewer answers on send

#### Scenario: Dismiss
- **WHEN** the user presses Escape in completion
- **THEN** the menu closes without submitting or losing the draft

### Requirement: Show mentions and attention
The WebUI SHALL highlight recognized mentions in eligible drafts and live and persisted mention-enabled text. It SHALL leave unknown tokens and literal legacy text plain. Agent replies calling @user SHALL have a visible mark with accessible text independent of color, retained after reload. User-authored @user MUST NOT receive the mark.

#### Scenario: Streaming token
- **WHEN** a reply streams "@us" then "er please choose"
- **THEN** the complete @user is highlighted and the reply shows the same attention indicator live and after reload

#### Scenario: Reference only
- **WHEN** an agent writes "@Reviewer agrees with @Unknown"
- **THEN** only @Reviewer is highlighted and no attention indicator appears
