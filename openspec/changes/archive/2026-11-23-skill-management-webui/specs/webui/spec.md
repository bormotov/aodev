# Spec Delta

## ADDED Requirements

### Requirement: Browse and author Skills

On servers advertising skills, the Skills screen SHALL list names and descriptions with cursor-based Load more and support creation and editing through labelled name, description, and Markdown body fields. Loading, empty, and failure states SHALL be distinct. Create and save SHALL use the existing HTTP contract and update the displayed list only after success.

#### Scenario: Browse multiple pages
- **WHEN** Skills span multiple pages
- **THEN** users can load subsequent pages without duplicate rows and retry a failed page request

#### Scenario: Create and edit a Skill
- **WHEN** a user saves valid name, description, and body values
- **THEN** the saved Skill appears with the server-returned values and remains editable by its stable ID

#### Scenario: Invalid or conflicting name
- **WHEN** saving returns validation_error or skill_name_conflict
- **THEN** the editor retains all entered values and displays the API problem with actionable field feedback

#### Scenario: Reserved metadata
- **WHEN** a Skill with a project label is edited
- **THEN** the name, description, and body form preserves that label through omission from the patch

### Requirement: Delete Skills with confirmation

Skill deletion SHALL require confirmation naming the Skill. Successful deletion SHALL remove its row. A rejected or failed deletion SHALL preserve the row and show the problem. skill_in_use SHALL explain that agent attachments, including archived agents, prevent deletion.

#### Scenario: Cancel deletion
- **WHEN** a user cancels the confirmation
- **THEN** no delete request is made and focus returns to the triggering control

#### Scenario: Delete a detached Skill
- **WHEN** deletion succeeds
- **THEN** the list refreshes and focus moves to a surviving control

#### Scenario: Attached Skill cannot be deleted
- **WHEN** deletion returns skill_in_use
- **THEN** the UI keeps the Skill visible and explains that the attachments must be resolved before deletion

### Requirement: Agent forms manage Skill attachments

On servers advertising skills, Agent create/edit forms SHALL offer labelled multiple selection with Skill names and descriptions and access to all list pages. Selection SHALL use opaque IDs, begin from the saved agent references, persist across pagination and retries, and preserve attachment order for retained IDs. Creation SHALL send selected skill_ids. Editing SHALL send replacement IDs only when selection changes.

#### Scenario: Select across pages
- **WHEN** a user selects Skills on different pages and saves a new agent
- **THEN** every selected ID is submitted once, in selection order

#### Scenario: Detach all
- **WHEN** a user clears all existing attachments and saves an active agent
- **THEN** the patch sends an empty skill_ids array

#### Scenario: Preserve attachments during unrelated edits
- **WHEN** a user edits other agent settings while Skill pages are loading, unavailable, or only partly loaded
- **THEN** the patch omits skill_ids and existing attachments remain intact

#### Scenario: A selected Skill disappears
- **WHEN** refresh or saving reports that a selected Skill is missing
- **THEN** the form retains the selection and other draft values, shows the failure, and supports refresh and explicit removal of the unavailable ID

#### Scenario: Archived agents
- **WHEN** an archived agent appears in Agents
- **THEN** its existing read-only behavior applies to Skill attachments as well

### Requirement: Session Details show captured Skills

Conversation Details SHALL display each available captured Skill's name and description and allow disclosure of its Markdown body using the session snapshot. A captured empty array SHALL show an explicit no-Skills state. Missing legacy skill data or a null agent snapshot SHALL be treated as unavailable information. Display SHALL remain based on the capture after live Skill edits or deletion.

#### Scenario: Shared Skill changes or disappears
- **WHEN** the live Skill is edited or deleted after session creation
- **THEN** Details continues to show the captured name, description, and body without looking up the live Skill

#### Scenario: Empty and legacy captures
- **WHEN** Details receives an empty skills array or a snapshot without the field
- **THEN** the former shows no attached Skills and the latter avoids claiming a known empty capture

### Requirement: Skills respect API capability availability

Without the skills capability, the UI SHALL hide Skills navigation and attachment controls and show an unavailable state on a direct Skills route. It SHALL issue no Skill management or selection requests. Existing captured Skill values supplied in a session SHALL remain viewable independently of live management availability. Authentication failures SHALL use existing sign-in recovery.

#### Scenario: Unsupported server
- **WHEN** a user opens the Skills route on a server without skills
- **THEN** the unavailable message appears inside the shell and no Skill API requests are made

#### Scenario: Session capture outlives capability availability
- **WHEN** a session response supplies captured Skill values on a server without skills management
- **THEN** Details renders the supplied values without fetching live Skill resources

### Requirement: Skill editing and disclosure are accessible and safe

Skill fields, selection controls, and body disclosure SHALL be keyboard-operable and usable at narrow widths and in both themes. Markdown body rendering SHALL apply the existing safe Markdown policy, rejecting raw HTML and remote images and protecting external links. Mutation controls SHALL prevent duplicate submission while pending.

#### Scenario: Markdown body contains unsafe content
- **WHEN** a Skill body contains raw HTML, remote images, or unsafe link destinations
- **THEN** its rendered disclosure follows the same safe rendering policy as assistant output

#### Scenario: Keyboard use and request failures
- **WHEN** a user edits or selects Skills with the keyboard and a request fails
- **THEN** labels and visible focus remain available, draft state is retained, and retry is accessible
