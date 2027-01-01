# webui Specification

## Purpose

Provide a contract-only browser interface for sessions and conversations, including recovery of detached streaming turns.

## Requirements

### Requirement: Form action order and spacing
The WebUI SHALL place whole-form actions in one right-aligned row at the bottom of each form or dialog. Buttons SHALL fit their content. The filled primary action, when present, SHALL come first, followed by secondary actions and then red outlined Delete or Archive. Cancel, Dismiss, Skip or equivalent opt-out SHALL be neutral and last. Adjacent buttons SHALL have a 0.35rem gap, doubled to 0.7rem immediately before the opt-out.

#### Scenario: Edit an existing resource
- **WHEN** the user edits an agent or project with permission to archive or delete it
- **THEN** the row contains Save, then Archive or Delete, then Cancel in visual and keyboard order
- **AND** each action appears once and Save keeps its primary styling even while disabled

#### Scenario: Fewer actions
- **WHEN** only Save and Cancel are available
- **THEN** their gap is 0.7rem with no space reserved for missing actions
- **AND** a lone primary button aligns to the right without stretching

#### Scenario: Start creation
- **WHEN** a catalog offers a primary New or Create button
- **THEN** it uses the same filled emphasis as a form's primary action

### Requirement: Local form controls
Actions that operate on part of a form SHALL be compact, secondary and right-aligned within that part, visually separate from final actions. Removing a draft participant SHALL use neutral styling.

#### Scenario: Configure participants
- **WHEN** editing participants for a new chat or a board run
- **THEN** each available Remove is at the right of its participant and Add is at the right below the list
- **AND** these controls do not submit the form or share the final action row

### Requirement: Button labels and compact presentation
Every WebUI button SHALL have a descriptive nonempty text title and an accessible name. Icon-only actions SHALL expose a hint on hover and keyboard focus. As available width shrinks, action rows SHALL prefer recognizable icons over text before moving secondary actions into an accessible overflow menu. Primary and opt-out actions SHALL remain directly reachable on one line.

#### Scenario: Narrow role editor on a wide screen
- **WHEN** the role editor pane shrinks until its action labels no longer fit
- **THEN** the row adapts to the pane without clipping, wrapping or losing available actions
- **AND** compact controls retain their names, titles, keyboard operation and disabled states
- **AND** widening the pane restores the full labels for normally labelled actions

### Requirement: Confirm irreversible operations
The WebUI SHALL require a separate confirmation dialog before irreversible operations. Destructive confirmation SHALL use a filled red button first with neutral Cancel last and initially focused. Dismissal SHALL leave the resource unchanged.

#### Scenario: Confirm or abandon deletion
- **WHEN** deletion is requested from a form or menu
- **THEN** the dialog identifies the target and preserves any existing impact preview
- **AND** only explicit confirmation proceeds, and closing restores focus to the trigger or a surviving control

### Requirement: Consistent conversation actions
Only eligible main conversation input SHALL offer the paired send and branch icons. Other input submission may use a single upward arrow. Scenario Stop SHALL use the same red square icon as turn Stop while retaining its own cancellation scope and location beside progress.

#### Scenario: Stop a scenario
- **WHEN** Ideas, Review or Debate offers Stop
- **THEN** the titled Stop icon requests cancellation of that run and remains distinct from group Stop all and question Dismiss

### Requirement: WebUI status dots lead their content

The WebUI SHALL place each existing status dot first in its local link, row, notice, tab, or control group. Each dot SHALL retain its state colors and accessible text.

#### Scenario: Read linked and inline status indicators

- **WHEN** the WebUI displays the System connection link, a status-bearing list row, a readiness result, or a session sidebar error notice
- **THEN** the dot appears before the visible label or message in that group at both wide and narrow viewport widths

### Requirement: Connect to a compatible API
The UI SHALL attempt the same-origin API on startup and offer an API base URL and bearer token when connection needs intervention. It SHALL show the implementation, API contract version, optional server release version and capabilities returned by `getInfo` on System only, and distinguish unreachable servers, unauthorized responses and unsupported API versions. After authentication it SHALL resolve the requested route, including the startup landing route.

#### Scenario: Connect to a compatible server
- **WHEN** a user connects to a reachable supported API
- **THEN** the UI opens the requested route or resolves the startup landing route
- **AND** server identity and capabilities are available on System only
- **AND** the API contract version and any reported server release version are identified separately

#### Scenario: Public info does not authenticate
- **WHEN** `getInfo` succeeds but a protected operation returns 401
- **THEN** the UI returns to sign-in and requests valid credentials

#### Scenario: Server unreachable
- **WHEN** startup cannot reach the API
- **THEN** the UI offers retry and explains how to start the server

### Requirement: System snapshot identifies the UI build
The System snapshot SHALL show the API contract version, the server release version when supplied by `getInfo`, and the WebUI release version with distinct labels. It SHALL show build time and source commit when those values are available in the running UI build, and SHALL clearly show unavailable values when they cannot be determined.

#### Scenario: Show API, server and UI versions
- **WHEN** the System snapshot is displayed and `getInfo` includes `server_version`
- **THEN** the snapshot labels `version` as the API version, displays `server_version` as the server version, and displays the WebUI release version separately

#### Scenario: Server release is not reported
- **WHEN** `getInfo` omits `server_version`
- **THEN** the System snapshot marks the server version as unavailable without substituting the API version

#### Scenario: Show known build metadata
- **WHEN** the WebUI build includes a build time and source commit
- **THEN** the System snapshot displays those values with distinct labels

#### Scenario: Build metadata is unavailable
- **WHEN** the WebUI build cannot determine its build time or source commit
- **THEN** the System snapshot marks the unavailable value explicitly

### Requirement: Browser credentials have explicit persistence
The token and base URL SHALL persist in local storage. A 401 from any operation SHALL return the user to sign-in. Sign-out SHALL clear saved credentials. The sign-in view SHALL provide a token field and point to `aodev token`.

#### Scenario: Remember choice changes persistence
- **WHEN** a user signs in successfully
- **THEN** the token persists in local storage for subsequent visits

#### Scenario: Sign out
- **WHEN** the user signs out
- **THEN** saved credentials are removed and sign-in is offered

### Requirement: Browse and manage agents
On servers advertising `agents`, the Agents screen SHALL present a compact, scrollable list beside the selected agent's settings, using the visual and interaction patterns of Backends and Integrations. On servers advertising `agent-scope`, the list SHALL use the active workspace. It SHALL show each record's name, backend, model or backend default, and archive status. Users SHALL be able to create agents and edit active agents through labelled forms for name, backend, model binding, system prompt, and maximum steps. The list pane SHALL offer Create agent and a labelled filter. The current row SHALL have a visible and accessible selected state. At narrow widths, the panes SHALL stack with the list above the detail. The list filter SHALL match agent names and IDs case-insensitively within loaded pages and communicate that scope. Filtering SHALL preserve the selected detail. Loading more SHALL remain available while filtered whenever a cursor remains, and new results SHALL be filtered with the current query. The Agents screen SHALL use `#/agents/<id>` for the selected agent and SHALL show a selection prompt at `#/agents` when the list has agents and creation is closed. An eligible agent SHALL open by direct link without requiring manual paging. Detail reads SHALL follow capability and workspace eligibility and distinguish missing or ineligible agents from retryable failures.

#### Scenario: Browse and resize on a wide screen
- **WHEN** the user browses a long agent list on a wide screen
- **THEN** the list scrolls within its pane and the selected agent's settings remain alongside it
- **AND** the divider can be adjusted by pointer or keyboard, and the width is remembered independently of Backends and Integrations

#### Scenario: Use Agents at a narrow width
- **WHEN** the user opens an agent at a narrow width in either theme
- **THEN** the list and settings stack, labels remain readable and controls remain usable without horizontal page scrolling

#### Scenario: Browse multiple pages
- **WHEN** the list spans multiple pages
- **THEN** users can load subsequent pages, including archived records, without duplicating records

#### Scenario: Create an agent
- **WHEN** a user submits valid settings with a configured backend
- **THEN** the saved agent appears in the list and becomes selectable in New chat

#### Scenario: Edit an agent's backend and model
- **WHEN** a user switches backends or switches an explicit model to the backend default
- **THEN** the form offers the backend-default option and the resulting backend's explicit model choices
- **AND** the saved agent reflects the chosen backend and model setting

#### Scenario: Save is rejected
- **WHEN** a save fails because of validation or an active name conflict
- **THEN** the form retains the entered values and displays the API problem so the user can correct them

#### Scenario: A match is on a later page
- **WHEN** the loaded rows contain no match but another page is available
- **THEN** the list explains that no loaded agents match and still offers Load more
- **AND** a matching agent on the next page appears once after loading

#### Scenario: Filtering hides the current row
- **WHEN** a filter excludes the selected agent
- **THEN** the detail stays open and clearing the filter restores the row with its selected state

#### Scenario: Select and reopen an agent
- **WHEN** the user selects an eligible agent by pointer or keyboard
- **THEN** the location identifies that agent and the detail shows its settings
- **AND** reload and browser Back and Forward resolve the corresponding selection

#### Scenario: Open an agent beyond the loaded list
- **WHEN** the user follows a link to an eligible agent whose row is on a later page
- **THEN** the detail resolves independently of list pagination
- **AND** the row has the selected state when its page loads

#### Scenario: The selected agent is missing or out of scope
- **WHEN** the ID is missing or is ineligible in the current workspace
- **THEN** the detail explains that the agent is unavailable and the list remains usable
- **AND** the pane shows no settings from an ineligible agent or a previous workspace

#### Scenario: Agent management is unsupported
- **WHEN** a compatible server without `agents` is connected and a user opens an agent detail link
- **THEN** the page explains the missing support and issues no agent API requests

### Requirement: Agent settings show which chats will be affected
The edit form for an existing agent SHALL show an affected-chat summary immediately above Save and explain that changes apply from each chat’s next turn. The summary SHALL include only chats that reference that agent. It SHALL list up to five recent chat titles, newest-updated first, show “and N more” for any additional recent chats, and show older chats only as an “Earlier” count, including zero. Recent means updated at or after the rolling 24-hour cutoff.

#### Scenario: Recent and older chats span multiple pages
- **GIVEN** the selected agent has seven recent chats and three older chats, and other agents also have chats
- **WHEN** the user opens its edit form and the summary finishes loading
- **THEN** the five most recently updated titles appear above Save with “and 2 more” and “Earlier: 3 chats”
- **AND** titles from older chats and chats for other agents are absent
- **AND** the summary says changes apply from each chat’s next turn

#### Scenario: A chat falls on the cutoff
- **WHEN** one chat was updated exactly 24 hours before the summary is calculated and another was updated just before that cutoff
- **THEN** the first chat is recent and the second contributes only to the earlier count

#### Scenario: Fewer than five recent chats
- **WHEN** the summary has four recent chats, including one without a title
- **THEN** it displays all four, using the standard untitled label where needed and omitting the overflow line

#### Scenario: No matches
- **WHEN** the selected agent has no chats
- **THEN** the summary displays “Earlier: 0 chats” with no recent titles or overflow line

### Requirement: The affected-chat summary is advisory
The Agent form SHALL indicate when the summary is loading or unavailable and only show counts from a complete result for the agent being edited. Summary availability SHALL have no effect on Save validation or submission. The create form SHALL omit the affected-chat summary.

#### Scenario: A later page fails to load
- **WHEN** a sessions page fails after at least one page succeeds
- **THEN** the form displays that the summary is unavailable and offers a retry
- **AND** it retains the draft and the user can submit valid settings directly

#### Scenario: The user switches agents while the summary loads
- **WHEN** the user opens another agent and the previous agent’s request completes
- **THEN** the form displays the new agent’s loading state or result

#### Scenario: Create an agent
- **WHEN** the user opens the create form
- **THEN** the affected-chat summary is absent

### Requirement: The Agent form offers models from the selected backend
For a backend with advertised catalog support, the Agent form SHALL offer the exact identifiers returned by discovery as explicit choices, retain the backend-default choice, and show loading, empty and failure states with a refresh action. For other backends, the form SHALL retain its configured-binding choices. For a `llamacpp` backend, the form SHALL also accept a user-entered model identifier and offer distinct identifiers saved on other agents using that same backend as suggestions.

#### Scenario: Select an Ollama model
- **WHEN** a user selects a supported Ollama backend and chooses a listed model
- **THEN** the existing Agent operation receives the exact identifier in `model`
- **AND** selecting backend default sends a null model when setting the binding

#### Scenario: Switch backends before the old request finishes
- **WHEN** a user changes backend while the old catalog is loading
- **THEN** the form clears the old model selection and shows only choices for the new backend
- **AND** a late response for the previous backend cannot replace those choices

#### Scenario: The catalog changes while editing
- **WHEN** a successful refresh no longer lists a newly selected model
- **THEN** the form identifies that choice as unavailable and requires a new choice before saving it
- **AND** an existing stored binding can still be retained for an edit on the same backend

#### Scenario: The catalog is empty or unavailable
- **WHEN** the catalog returns no models or a request fails
- **THEN** the form explains the state and allows a retry or saving with backend default
#### Scenario: The catalog is empty or unavailable

- **WHEN** the catalog returns no models or a request fails
- **THEN** the form explains the state and allows a retry or saving with backend default
- **AND** a failed fetch never exposes a stale list as fresh choices

#### Scenario: Enter a llama.cpp model identifier

- **WHEN** a user creates or edits an agent on a `llamacpp` backend and enters an identifier not present among the suggestions
- **THEN** the form submits that exact identifier as the agent model

#### Scenario: Suggest identifiers saved on the same backend

- **WHEN** the model field is opened for a `llamacpp` backend with other agents that have explicit model identifiers
- **THEN** the form offers each distinct identifier used by agents on that backend as a selectable suggestion
- **AND** identifiers from other backends are not offered
- **AND** the user can still enter an identifier absent from the suggestions

### Requirement: Agent model picker explains an unset backend default

The agent form SHALL explain the unset default when the selected backend advertises model discovery and its configured model is null. The form SHALL explain that generation requires a catalog selection or a configured backend default, and SHALL preserve the ability to save an agent with a null model.

#### Scenario: No model is selected and no default exists

- **WHEN** a user chooses a catalog backend with no default and leaves the agent model unset
- **THEN** the model field explains how to choose a model or configure the backend default
- **AND** the catalog's loading, empty, and failure states remain distinct

#### Scenario: Backend supplies an intrinsic model

- **WHEN** a user selects Apple Foundation Models or stub with a null model field
- **THEN** the form does not prompt the user to configure a model on the basis of that null field

### Requirement: Archive an agent
The Agents screen SHALL ask for confirmation before archiving an active agent, explaining the effect on new and existing conversations. Archived agents SHALL remain visible as read-only records and SHALL be excluded from New chat. The Agents screen SHALL open the existing create and edit forms in the detail pane and show read-only details for archived agents. After a successful create or edit, the pane SHALL remain on the saved agent while it is eligible. Archiving SHALL use the existing confirmation and, on success, show the updated archive status and read-only detail.

#### Scenario: Confirm archival
- **WHEN** the user confirms and the API successfully archives an agent
- **THEN** the row shows the archived state and the agent is no longer selectable for new conversations
- **AND** existing conversations using that agent remain accessible

#### Scenario: Cancel or fail to archive
- **WHEN** the user cancels or the archive request fails
- **THEN** the UI does not mark the row archived based on that action
- **AND** a request failure is displayed to the user

#### Scenario: Create or edit with the list open
- **WHEN** the user saves a new or edited agent
- **THEN** the pane shows the saved agent and the catalog reflects the saved values on its loaded pages
- **AND** a rejected save keeps the draft and displays the API problem in the pane

#### Scenario: Archive the selected agent
- **WHEN** the user confirms archival and the request succeeds
- **THEN** the detail stays on that agent and shows its name, backend, model or backend default and archived status without edit or archive controls
- **AND** a visible row shows the archived status

### Requirement: Handle servers without agent support
The WebUI SHALL use the advertised `agents` capability to determine availability of agent management and new-chat creation. On compatible servers without it, both routes SHALL explain that the feature is unavailable and SHALL issue neither agent API calls nor session creation requests. Existing sessions SHALL remain accessible.

#### Scenario: Open a feature on a server without agents
- **WHEN** a user opens Agents or New chat on a compatible server that does not advertise `agents`
- **THEN** the page explains the missing support and offers no creation or editing controls
- **AND** the user can still open existing conversations

### Requirement: Browse and manage sessions
The UI SHALL list sessions newest-updated first with cursor-based load more. Rows SHALL be two-line navigation links. The first line SHALL show the title or a muted dash. The metadata line SHALL show last activity, the configured agent's participant name when available, and a nonzero message count in square brackets without the word “messages”, in that order. A running turn SHALL be marked by a status dot before the session title when the session is not waiting for an answer. The accessible row name SHALL describe the running state when the dot appears. The agent name SHALL come from the participant whose kind is `agent` and whose ID matches the session's `agent_id`. The name SHALL be omitted when no matching participant label is available. A zero message count SHALL remain hidden. Accessible row names SHALL continue to describe the message count. New chat SHALL let users select an active agent and submit its `agent_id`, with `project_id` only when an eligible project is selected. The UI SHALL support renaming in the header and confirmed deletion from either menu.

#### Scenario: Open a session by link
- **WHEN** a user opens a hash URL for a session
- **THEN** the UI opens that session without server-side route rewriting

#### Scenario: Read compact session rows
- **WHEN** a row has an empty title, one message, a last activity time, and an agent participant label
- **THEN** it displays a muted dash with an accessible fallback name
- **AND** its metadata shows the last activity, agent name, and `[1]` in that order
- **AND** the accessible row name describes the one-message count
- **AND** session IDs and backend IDs are absent from row text

#### Scenario: Show a plural message count compactly
- **WHEN** a session row has four messages
- **THEN** its message count appears as `[4]` without the word “messages”

#### Scenario: Agent label is unavailable
- **WHEN** a session has no participant whose kind and ID match its configured agent, or that participant has no label
- **THEN** the row omits the agent name and keeps the last activity before the message count

#### Scenario: Start a conversation with an agent
- **WHEN** a user selects an active agent from the available agent pages and submits New chat
- **THEN** the WebUI posts its ID as `agent_id` without inline backend, model, prompt, or maximum steps
- **AND** it opens the returned session and remembers the agent after success

#### Scenario: No active agents
- **WHEN** agent loading completes and there are no active agents
- **THEN** New chat disables submission and links to Agents to create one

#### Scenario: The selected agent becomes unavailable
- **WHEN** creation returns `agent_archived` or `agent_not_found`
- **THEN** New chat shows the failure, refreshes the list, and clears the rejected selection so the user can choose another agent

#### Scenario: Delete a session from the list
- **WHEN** a user hovers over a row, focuses within it by keyboard, or uses touch
- **THEN** the row overflow trigger is available and exposes Delete with confirmation
- **AND** the row exposes no inline Rename or Delete action

#### Scenario: Delete an active session
- **WHEN** deletion returns `409 session_busy`
- **THEN** the UI explains that the session has a running turn

#### Scenario: A session waits for an answer
- **WHEN** a session summary reports that the active turn is waiting for user input
- **THEN** the row displays a visible waiting label in the activity position and includes it in the accessible row name
- **AND** the row returns to the running indicator or idle state when refreshed data shows the wait has ended

#### Scenario: A turn is running
- **WHEN** a session has an active turn and is not waiting for an answer
- **THEN** the running status dot appears before the title or its fallback dash, including in nested session rows
- **AND** the accessible row name includes the running state
- **WHEN** that turn finishes or starts waiting for an answer
- **THEN** the running dot disappears

### Requirement: Display the complete persisted transcript
The UI SHALL fetch all message pages in ascending order and render typed content parts by role, including user and assistant text, collapsed reasoning, and collapsible tool calls and results with formatted JSON. Recognized structured user-input calls and linked outcomes SHALL be rendered as question cards. Unknown response fields SHALL be ignored. Unknown content part types SHALL render as collapsed auxiliary blocks that identify the unsupported type without displaying its payload.

#### Scenario: Messages span pages
- **WHEN** a session has more messages than one page
- **THEN** the UI displays all pages in their stored order

#### Scenario: Unknown content part
- **WHEN** a persisted message contains a content part type the WebUI does not recognize
- **THEN** the WebUI displays a collapsed auxiliary block identifying that type
- **AND** it does not display the unknown part's payload

### Requirement: Compact conversation header

The conversation header SHALL use minimal vertical space for its title, message count, activity date, and actions. The actions control SHALL use compact sizing consistent with the reduced header.

#### Scenario: View a conversation header

- **WHEN** a user opens a conversation with identity and activity metadata
- **THEN** its title and available metadata remain readable in a compact header
- **AND** the actions control and badges do not inflate the header height

### Requirement: Document-like transcript blocks
The transcript SHALL remain a single document. User messages SHALL have a distinct palette-derived background band across the transcript content width. Agent prose and activity SHALL share the document background. User and agent prose SHALL share alignment and type size, with readable contrast on their respective backgrounds. Spacing SHALL distinguish contributions and paragraphs. Compact auxiliary rows SHALL be indented under the relevant agent contribution.

#### Scenario: Read adjacent contributions
- **WHEN** adjacent contributions from different authors are visible in a conversation
- **THEN** their text shares a left edge
- **AND** the user message has a distinct background band while the agent contribution uses the document background
- **AND** both contributions retain the document layout without card borders

#### Scenario: A user message is awaiting persistence
- **WHEN** the conversation shows an optimistic user message and then reconciles it with the stored message
- **THEN** the user background remains visible across the transition

#### Scenario: Read different content kinds in one contribution
- **WHEN** an assistant contribution contains prose and auxiliary content such as reasoning, a tool call, generation details, or an unknown part
- **THEN** the auxiliary rows share the document background and use indentation and secondary typography to show their relationship to the prose

### Requirement: Configurable transcript palettes
The WebUI SHALL support blue, brown, and sand palettes selected by application configuration and applied when the page loads. Blue SHALL be the default. Sand SHALL use readable light-theme text and brown and blue SHALL use dark palette tones. Theme variables SHALL supply the document surface, user background, and foreground colors without component-specific palette changes.

#### Scenario: Load with the default palette
- **WHEN** the configured palette is absent
- **THEN** the WebUI uses the blue palette

#### Scenario: Load with a configured palette
- **WHEN** the application configuration selects brown or sand
- **THEN** the WebUI applies that palette to the document surface, user background, and their foregrounds at load time
- **AND** it does not require a runtime palette control

### Requirement: Identify transcript authors at contribution boundaries
User contributions SHALL begin with their text and retain an accessible author label. Each consecutive contribution by the same agent SHALL begin with one author heading containing a small agent icon and the matching session participant name when available. A new user contribution or change of agent author SHALL begin a new contribution. Tool results SHALL retain their own message identity and SHALL NOT cause a repeated agent heading between steps of the same contribution.

#### Scenario: Read several steps by one agent
- **WHEN** a user message is followed by multiple steps by a named agent, including a linked tool result between steps
- **THEN** the user text has no visible role heading
- **AND** the agent name and icon appear once at the start of the agent contribution

#### Scenario: The agent author changes or has no label
- **WHEN** the next assistant message has a different author identity
- **THEN** a new heading uses the matching participant label or a neutral Agent label if none is available
- **AND** the UI does not attribute the message to another participant

### Requirement: Read and expand individual activity rows
Thinking, tool calls, and tool results SHALL have separate, initially collapsed inline rows with distinct icons, hover titles, and accessible names. Rows with visible text SHALL have a trailing chevron. Each row SHALL expand independently in place by pointer or keyboard. Associated calls and results SHALL share an indentation level and preserve their positions in chronological order.

#### Scenario: Read compact activity controls
- **WHEN** reasoning, a tool call, and a result are present
- **THEN** the Thinking row shows a lightbulb and trailing chevron with no visible label
- **AND** the tool rows show their icons and available names and previews without generic Tool or Tool result prefixes

#### Scenario: Read reasoning on disclosure
- **WHEN** the user opens Thinking for a step with reasoning text
- **THEN** the reasoning is visible as literal text with its line breaks
- **AND** empty or whitespace-only reasoning does not create a disclosure

#### Scenario: Reasoning is streaming
- **WHEN** the current assistant step is streaming reasoning and reduced motion is not requested
- **THEN** its lightbulb pulses smoothly with a peak visibly more prominent than the resting icon on the active chat palette
- **AND** the pulse stops when reply text begins, the step advances, the turn waits for user input, or the turn stops

#### Scenario: Reduced motion is requested
- **WHEN** the current assistant step is streaming reasoning and reduced motion is requested
- **THEN** the lightbulb stays static and its Thinking disclosure remains available

#### Scenario: A result arrives with intervening activity
- **WHEN** multiple calls or assistant text appear before an earlier call's result
- **THEN** the result remains in its chronological position at the activity indentation
- **AND** the transcript identifies its matching call without inferring the relationship from adjacency

#### Scenario: A result has no matching call in the available transcript
- **WHEN** a result arrives before its matching call can be resolved or a historical result has no matching call
- **THEN** its own expandable row remains visible without attribution to another call

#### Scenario: Open the same turn during and after execution
- **WHEN** a turn streams a call and a result and later reconciles to stored messages
- **THEN** the call and result appear as separate disclosures in both states
- **AND** reconciliation leaves only one row for each entry

### Requirement: Preview compact tool activity
The WebUI SHALL display readable tool argument previews and non-exec result previews as literal text
in their disclosure labels when suitable. When a tool call carries a server-resolved `label`, the
WebUI SHALL prefer it over an argument-derived preview and SHALL use it for both the call row and
its linked result row. A result row with both a label and a usable first-line preview SHALL show
`<tool>: <label>: <first line>`. Exec results SHALL use the dedicated outcome-and-count summary
instead. Each preview SHALL fit one line, with ellipsis when shortened and the trailing chevron
visible. Expanded rows SHALL expose the full available content.

#### Scenario: A load_skill call names the loaded Skill

- **WHEN** a `load_skill` call carries a server label naming the attached Skill and its result has a first line
- **THEN** the call row reads `load_skill: <skill name>`
- **AND** the result row reads `load_skill: <skill name>: <first line fragment>`
- **AND** expanding either row still shows the complete arguments or result

#### Scenario: A labeled result has no useful first line

- **WHEN** a labeled call's result is empty or contains structured output with no useful plain-text preview
- **THEN** the result row still reads `<tool>: <label>`

#### Scenario: A call has no server label

- **WHEN** a tool call carries no label and has a readable argument or path
- **THEN** the call row keeps the argument-derived preview
- **AND** its result row keeps the existing tool-name prefix

#### Scenario: A search or extraction call has a readable argument

- **WHEN** a call provides a query, URL, URL list, or title and no server label
- **THEN** the call row previews that value

#### Scenario: A call and its result have short values
- **WHEN** a tool call contains a short command or path and a non-exec result is short plain text
- **THEN** the call shows the command or path and the result shows its text in their respective labels
- **AND** expanding either row shows the complete arguments or result respectively

#### Scenario: A result has no useful short preview
- **WHEN** the result is empty or contains structured output that has no useful plain-text preview
- **THEN** the result still has an identifiable row with its full available output on disclosure

### Requirement: Show disk Skill identifiers in the registry

The Skills page SHALL show each disk Skill's opaque registry identifier at the end of its source row
while keeping the source layout and path visible.

#### Scenario: A package Skill shows its identifier

- **WHEN** the Skills page lists a disk Skill with a package layout
- **THEN** its source row reads `<Package> · <path> (skill_id: <skill_id>)`

#### Scenario: A flat Skill shows its identifier

- **WHEN** the Skills page lists a disk Skill with a flat-file layout
- **THEN** its source row reads `<Flat file> · <path> (skill_id: <skill_id>)`

### Requirement: Summarize exec results compactly
Collapsed exec tool results SHALL show an outcome token followed by comma-separated stdout and stderr line counts instead of a stdout excerpt. The outcome SHALL be `OK`, `EXIT(<code>)`, `SIGNAL(<number>)`, or `TIMEOUT` as defined by the scenarios below. The counts SHALL appear only for streams that produced at least one line, with `(empty)` when neither stream produced a line.

#### Scenario: Successful run with output on both streams
- **WHEN** an exec result reports `exit_code=0` with two stdout lines and one stderr line
- **THEN** its collapsed label ends with `OK, stdout: 2, stderr: 1`
- **AND** the label shows no stdout content excerpt

#### Scenario: Successful run with no output
- **WHEN** an exec result reports `exit_code=0` with both streams empty
- **THEN** its collapsed label ends with `OK, (empty)`

#### Scenario: Nonzero exit code
- **WHEN** an exec result reports `exit_code=2` with one stdout line and no stderr lines
- **THEN** its collapsed label ends with `EXIT(2), stdout: 1`

#### Scenario: Signal or timeout outcome
- **WHEN** an exec result reports a signal or a timeout instead of an exit code
- **THEN** its collapsed label shows `SIGNAL(<number>)` or `TIMEOUT` in place of `OK` or `EXIT(<code>)`
- **AND** it still shows the stdout and stderr line counts

#### Scenario: Line counting ignores a trailing newline
- **WHEN** a stream contains `one\ntwo\n` or contains only empty or whitespace-only text
- **THEN** the first stream contributes `2` to its line count and the second contributes no count

### Requirement: Render expanded JSON and YAML as collapsible trees
Expanded tool results, including each exec stream, SHALL detect JSON and YAML content and render it as an interactive tree instead of literal text. Every object, array, or mapping node SHALL be collapsible and expandable independently by pointer and keyboard. A detected document SHALL keep all scalar values readable while collapsed ancestors hide only their nested children.

#### Scenario: Exec stdout is a JSON object
- **WHEN** an exec stdout stream contains a JSON object such as `openspec ... --json` output
- **THEN** the expanded result shows the object as a tree with collapsible nodes
- **AND** expanding a node reveals its keys and values

#### Scenario: A tool result is a YAML document
- **WHEN** a tool result parses as a YAML document
- **THEN** the expanded result shows the document as a tree with collapsible nodes

#### Scenario: Nested nodes start in a readable state
- **WHEN** a large structured document has several nesting levels
- **THEN** top-level nodes are visible and deeper nodes can be revealed one level at a time

### Requirement: Render expanded Markdown with collapsible headings
Expanded tool results that are detected as Markdown SHALL render through the shared safe Markdown renderer. Heading sections SHALL be collapsible and nested by heading level so collapsing a heading hides its body and its lower-level subsections.

#### Scenario: A Markdown tool result has nested headings
- **WHEN** a tool result contains a document with `#`, `##`, and `###` headings and body text
- **THEN** the expanded result renders the headings and body as Markdown
- **AND** collapsing a `##` heading hides its body and `###` subsections but not the parent `#` section

#### Scenario: Unsafe Markdown content
- **WHEN** a Markdown tool result contains raw HTML, a remote image, or an unsafe link
- **THEN** the raw markup does not execute, the image does not load, and the link keeps the existing safe-link behavior

### Requirement: Preserve raw tool result text when detection fails
The WebUI SHALL keep tool result text readable as literal text when it is not detected as JSON, YAML, or Markdown or when parsing fails. Detection and rendering SHALL NOT alter the stored result, drop content, or imply success for an unclassified result.

#### Scenario: Malformed structured content
- **WHEN** a tool result begins like JSON or YAML but cannot be parsed
- **THEN** the expanded result shows the original text literally

#### Scenario: Plain text result
- **WHEN** a tool result is ordinary non-Markdown text
- **THEN** the expanded result keeps its line breaks and whitespace as before

### Requirement: Keep generation details and notable states available
Routine generation metadata SHALL be initially collapsed behind an icon-only document disclosure with a hover title and an accessible name. Actionable structured questions, failed or cancelled turn outcomes, and explicitly known tool failures SHALL remain apparent without opening routine activity or details. A returned result alone SHALL NOT imply success.

#### Scenario: Read an answer with generation metadata and an actionable question
- **WHEN** an assistant generation has model and token metadata and the turn requests structured user input
- **THEN** the question remains directly actionable in the document
- **AND** the model and token metadata can be read by expanding the generation details

#### Scenario: Read an unclassified or failed result
- **WHEN** a tool returns data without a known status
- **THEN** the result appears without a success claim
- **AND** when a failure is supplied explicitly, its status remains visible while collapsed

### Requirement: Render model output safely
Assistant Markdown SHALL reject raw HTML and remote images. Links SHALL open in a new tab with `noopener noreferrer`; code blocks SHALL offer copying.

#### Scenario: Hostile output
- **WHEN** model output contains HTML, an unsafe link or a remote image
- **THEN** it cannot execute markup or unsafe link schemes and does not load the image

### Requirement: Render GitHub-flavored Markdown tables
Assistant Markdown SHALL render GitHub-flavored Markdown tables as semantic table elements with a header row and body rows instead of literal pipe text. A table SHALL use the available content width, and a table wider than its container SHALL scroll horizontally inside the transcript without widening the page or shrinking running prose.

#### Scenario: Read an authored table
- **WHEN** an assistant reply contains a GFM pipe table with a header separator row
- **THEN** each authored row renders as a table row with its header and body cells in the original column order
- **AND** the pipe characters and separator row are not shown as prose

#### Scenario: View a table in a narrow window
- **WHEN** a rendered table is wider than the available content width
- **THEN** the table keeps its columns and scrolls horizontally inside the transcript
- **AND** surrounding prose keeps its reading measure and the page does not scroll horizontally

#### Scenario: Read a table in a Skill body
- **WHEN** a Skill body or install preview contains a GFM table
- **THEN** it renders as a table under the same safe Markdown policy as assistant output

### Requirement: Support standard GFM extensions under the safe Markdown policy
The WebUI SHALL parse the standard GitHub-flavored Markdown extensions, including strikethrough, autolinks and task lists, in every surface that uses the shared safe Markdown renderer. These extensions SHALL preserve the existing restriction on raw HTML, remote images and unsafe link schemes.

#### Scenario: Read strikethrough and an autolink
- **WHEN** an assistant reply contains struck text and a bare URL
- **THEN** the struck text renders with strikethrough
- **AND** the URL becomes a link that opens in a new tab with `noopener noreferrer`

#### Scenario: Read a task list
- **WHEN** an assistant reply contains a GFM task list
- **THEN** each item renders as a list item with a disabled checkbox reflecting its checked state
- **AND** the checkbox is not interactive

#### Scenario: Unsafe content in a supported extension
- **WHEN** a table cell or another GFM construct contains raw HTML, a remote image or an unsafe link
- **THEN** the markup cannot execute, the image does not load and the link does not navigate to the unsafe scheme

### Requirement: Send and cancel turns
Enter SHALL submit nonempty composer text, Shift+Enter SHALL insert a newline, and sending SHALL be disabled during an active turn. A per-turn backend override SHALL be optional. Stop SHALL request cancellation and reflect the actual returned or streamed outcome. When a submitted message or chat command is accepted and the input is cleared, the textarea SHALL return to its one-line resting height, including when it was expanded by pasted multi-line text.

#### Scenario: Submit a turn
- **WHEN** a turn is accepted
- **THEN** the user message appears immediately, is reconciled by its returned id, and streaming begins

#### Scenario: Busy session on send
- **WHEN** sending returns `409 session_busy`
- **THEN** the UI obtains the active turn from the session and attaches to it without presenting the unsent text as stored

#### Scenario: Use the compact composer
- **WHEN** the conversation composer is empty
- **THEN** the textarea occupies one line plus padding and has an accessible name
- **AND** it grows to about eight lines as the user types, then scrolls internally
- **AND** an accessible Send icon remains visible inside the control whether or not there is a draft
- **AND** during an active turn, the Send icon is replaced by an accessible square Stop icon
- **AND** the Stop icon uses the red danger color treatment

#### Scenario: Reset height after sending pasted text
- **WHEN** a user pastes and submits multi-line text and the server accepts the message or command
- **THEN** the input is cleared and the textarea returns to its one-line resting height

### Requirement: Keep the chat composer ready for typing
While an active turn disables the composer, the composer SHALL regain keyboard focus when it becomes editable again, unless another control already holds focus, so the next typed character is accepted.

#### Scenario: Resume typing after a turn
- **WHEN** an active turn ends and the composer becomes editable with no other control holding focus
- **THEN** focus moves to the composer
- **AND** the first typed character appears in the composer

#### Scenario: Keep focus on another control
- **WHEN** a turn ends while the user has focused another control
- **THEN** focus stays on that control
- **AND** the composer does not take focus from it

### Requirement: Show streamed turn progress
The UI SHALL build a draft from ordered text and reasoning deltas, tool calls and results. The draft
SHALL distinguish model output by the author's `kind` and `id` together with the step. Each
authoritative `model.responded` message SHALL replace its corresponding draft. Tool results SHALL
remain linked to their calls by call id. A terminal event SHALL stop streaming and refresh persisted
messages; failed and cancelled outcomes SHALL remain visibly marked. Live assistant prose SHALL appear only when reply text is available.

#### Scenario: Multi-step turn completes
- **WHEN** a turn streams assistant output, a tool call and a subsequent assistant response
- **THEN** the UI displays each step in order without duplicating authoritative messages
- **AND** replaces transient reconstruction with the stored transcript when the turn ends

#### Scenario: Failure or cancellation
- **WHEN** a turn fails or is cancelled
- **THEN** the UI displays its failure reason and detail or a cancellation marker respectively

#### Scenario: Authors share a step number

- **WHEN** deltas from distinct authors share a step number and one author produces an authoritative
  response
- **THEN** the UI keeps the authors' content distinct and replaces only the corresponding author's
  draft
- **AND** it retains the existing rendering and event order

#### Scenario: A resumed delta identifies its author

- **WHEN** the first replayed delta arrives after its model request event
- **THEN** the UI associates the delta with the author on the event and assembles its draft

#### Scenario: The UI connects to a server with older v1 stream events

- **WHEN** a model event lacks an event-level author
- **THEN** the UI uses the embedded message author when available and continues to assemble legacy
  step drafts

#### Scenario: The assistant step has no reply text yet
- **WHEN** an active step has no reply text, including when it only has reasoning
- **THEN** the transcript omits “Waiting for response…” and leaves the reply prose area empty
- **AND** any available reasoning is accessible through the Thinking disclosure
- **AND** the reply starts appearing as its text arrives

### Requirement: Recover the event stream
The UI SHALL read authenticated SSE with fetch, parse split frames, LF and CRLF, heartbeat comments, multiline data, event and id fields, and retry dropped streams with exponential backoff and jitter from the last processed event id.

#### Scenario: Resume after a disconnect
- **WHEN** the stream drops after an event has been processed
- **THEN** the UI reconnects with `Last-Event-ID` and applies replay without duplicate output

#### Scenario: Events have expired
- **WHEN** the stream returns `410 events_expired`
- **THEN** the UI recovers an active structured-input turn by refreshing persisted state and opening a fresh stream when supported
- **AND** if fresh streaming is unavailable, it refreshes pending input and transcript state while polling the turn until terminal
- **AND** it retains terminal polling and transcript refresh for servers without structured input support

#### Scenario: Reload during a turn
- **WHEN** a user opens or reloads a session with an active turn
- **THEN** the UI reattaches and rebuilds the draft from replayed events

### Requirement: Present errors and accessible states
The UI SHALL show problem title and detail with code in a details section, network errors with retry, and loading and empty states. It SHALL support keyboard controls, labelled inputs, dialog focus handling, responsive two-pane and drawer layouts, and system light and dark preferences. Streaming tokens SHALL NOT be announced individually; finished messages SHALL be announced.

#### Scenario: Network request fails
- **WHEN** a request fails due to a network error
- **THEN** a retryable banner is displayed

#### Scenario: Narrow viewport
- **WHEN** the viewport is narrow
- **THEN** the session list is available in a keyboard-operable drawer and the conversation remains usable

### Requirement: WebUI presents typed reasoning and generation
The UI SHALL render the refined role and part union, keep reasoning in a collapsed thinking block by default, and show available backend, model, finish reason and token usage on assistant messages. Streamed deltas SHALL be rendered according to their part type.

#### Scenario: Reasoning and metadata
- **WHEN** a stored assistant reply includes reasoning and generation metadata
- **THEN** reasoning is collapsed by default
- **AND** the available backend, model, finish reason and token usage are displayed

### Requirement: Fragment login
The UI SHALL read a `#token=` login fragment, save the token and remove the fragment with history replacement before routing begins.

#### Scenario: Login link and reload
- **WHEN** a valid login link is opened and the page is reloaded
- **THEN** the application opens without a sign-in prompt and the token is absent from the address bar

### Requirement: Useful not-found views
An unknown app route SHALL show a page-not-found view; a `session_not_found` response SHALL show a session-not-found view. When signed in, each SHALL appear inside the shell and link to session navigation; when signed out, each SHALL offer sign-in. Each SHALL link to the session list when signed in and offer sign-in when signed out.

#### Scenario: Missing session
- **WHEN** a signed-in user opens a nonexistent session
- **THEN** the UI explains that it was not found and links to the session list

### Requirement: Conversation identity and details

The conversation header SHALL show the editable title or a muted dash, available participant names as chips, message count and last activity. It SHALL identify the configured agent by its session participant label when available, with the session's agent ID as fallback. Agent and project identities SHALL appear as chips without visible category prefixes, and the header SHALL NOT show a session backend badge. Its menu SHALL offer Rename, Copy session ID, Details and Delete. Details SHALL show the session ID with a copy action, creation and last-activity timestamps, and available participant and current resolved agent configuration data.

#### Scenario: Rename and inspect a conversation

- **WHEN** the user activates the title or chooses Rename from the header menu
- **THEN** the title becomes editable in place and a successful save updates both header and list

#### Scenario: Open conversation details

- **WHEN** the user opens Details from the header menu
- **THEN** a popover shows the session ID, full timestamps and any available current backend, model setting, system prompt, maximum steps and participant information
- **AND** it shows the configured agent's ID when supplied

#### Scenario: Identify the configured agent among participants

- **WHEN** the session names multiple participants and supplies an agent ID
- **THEN** the header identifies the agent by the label of the agent participant with that ID, or by the ID if the label is absent

#### Scenario: Read header identities without category labels

- **WHEN** the header shows an agent and a project
- **THEN** each chip shows only its name without an "Agent" or "Project" prefix
- **AND** the header does not show a backend badge

#### Scenario: An agent changes after a conversation starts

- **WHEN** a user opens or refreshes an existing session after its agent is edited or archived
- **THEN** the session still identifies the configured agent and Details shows its current resolved configuration and attached Skills
- **AND** the next turn uses that current configuration

#### Scenario: Participant data unavailable

- **WHEN** the API supplies configuration without participant identity
- **THEN** the UI omits participant names and uses a generic composer placeholder

#### Scenario: Delete from the header

- **WHEN** the user selects Delete in the header and confirms
- **THEN** successful deletion removes the session from the list and navigates away from its route

#### Scenario: Configuration changes while a turn is running

- **WHEN** an agent is edited while a turn is running and the session details are refreshed
- **THEN** the details show the current agent values
- **AND** the running turn remains unaffected

### Requirement: Session activity labels
Activity labels SHALL use the same local calendar grouping as the sidebar and expose the full timestamp in a tooltip. The creation timestamp SHALL appear in conversation Details.

#### Scenario: Format last activity across date boundaries
- **WHEN** last activity is today, yesterday, in Previous 7 days, or older
- **THEN** the compact label is respectively the time, Yesterday, the abbreviated weekday, or the date

### Requirement: Full-width transcript
The transcript SHALL span its content area with consistent horizontal padding. Running prose SHALL have a configurable reading measure. Code blocks, tables and tool blocks SHALL use the available content width.

#### Scenario: View a conversation in a wide window
- **WHEN** the content area exceeds the prose measure
- **THEN** message rows, code blocks, tables and tool blocks use the available width while running prose stops at its measure

### Requirement: Continuous assistant text
Consecutive text deltas within a single uninterrupted run of one assistant response SHALL form one text part. The streamed and stored transcript SHALL render adjacent assistant text fragments in that run as one Markdown block, preserving the original characters and authored Markdown structure. Message, step, author, reasoning, tool activity, and other typed content boundaries SHALL keep distinct prose runs separate wherever those boundaries are available in the transcript data.

#### Scenario: Render a single paragraph from fragments
- **WHEN** several text deltas form a single paragraph with no authored Markdown break
- **THEN** the streamed draft and the stored reply each display one paragraph with the original text
- **AND** the assembled assistant message contains one text part for that run

#### Scenario: Preserve authored structure
- **WHEN** an assistant reply contains an explicit Markdown paragraph break and then alternates between prose and reasoning in one step
- **THEN** the authored paragraphs are visible as they arrive
- **AND** each Thinking row stays between the prose runs that surround it during streaming and in saved history

#### Scenario: Keep consecutive messages from one author separate
- **WHEN** consecutive assistant steps by the same author end and begin with prose
- **THEN** the last prose block of the earlier message and the first prose block of the later message remain separate in the live and stored transcript
- **AND** the contribution retains a single author heading

### Requirement: Keep transcript layout stable when a turn settles
The live and stored transcript SHALL apply the same spacing and indentation to equivalent ordered content blocks and message boundaries. When reconciliation supplies equivalent content, the visible block sequence, paragraph count, and distances between blocks SHALL remain stable at the same transcript width and disclosure state.

#### Scenario: Reconcile a multi-paragraph turn with tool activity
- **GIVEN** a fixed viewport width and a turn with fragmented assistant prose, authored paragraphs, a Thinking row, a tool call with its linked result, and a follow-up reply
- **WHEN** the streamed and acknowledged blocks are replaced by equivalent saved messages
- **THEN** the same paragraphs and disclosures appear once each in the same order and at the same block boundaries
- **AND** indentation and vertical gaps between the corresponding visible blocks match before and after reconciliation

#### Scenario: An authoritative response differs from its draft
- **WHEN** an authoritative message supplies changed content or a boundary absent from the deltas
- **THEN** the transcript displays that message's structure and content in place of the matching draft

### Requirement: System displays service inventory
System SHALL display the inventory of components supplied by the API, including storage type and details, memory, tools with availability, and existing API capabilities. Configuration filename, source, and contents in the inventory response SHALL NOT be displayed.

#### Scenario: Running service with configuration and tools
- **WHEN** the authenticated inventory includes configuration data, SQLite storage, and available and unavailable tools
- **THEN** System shows the storage path and each tool with its availability
- **AND** it does not show the configuration filename, source, or contents

#### Scenario: Inventory unsupported
- **WHEN** a compatible server does not support inventory
- **THEN** System shows the existing information and indicates inventory is unavailable

### Requirement: System presents backends compactly

System SHALL show configured backends in compact rows with their identifier, kind and available model, a link to backend details, and an accessible readiness check with status and detail. Rows SHALL remain usable at narrow widths and in both themes.

#### Scenario: Inspect and check a backend

- **WHEN** a user views a backend row and runs its readiness check
- **THEN** the row shows the result and the detail link remains available

#### Scenario: Check a catalog backend without a default

- **WHEN** a backend row or detail receives a check result reporting that no default was checked
- **THEN** the result displays the scope and guidance supplied in the detail
- **AND** a supported model catalog remains usable independently of the check

### Requirement: Backend details show a refreshable model catalog
System backend details SHALL load the model catalog when the server and backend advertise support. The page SHALL show the returned identifiers and an accessible Refresh action scoped to that backend, with distinct loading, empty and error states.

#### Scenario: Refresh the displayed model list
- **WHEN** the user opens a supported backend and activates Refresh after the provider's models have changed
- **THEN** the page requests the catalog again and replaces the displayed list with the result
- **AND** the user can still run the separate readiness check

#### Scenario: Refresh fails
- **WHEN** a refresh fails after a successful load
- **THEN** the page retains the last successful list, marks it as out of date, and offers another refresh

#### Scenario: Catalog is unsupported
- **WHEN** the server or backend does not advertise catalog support
- **THEN** the page keeps its existing backend details and issues no catalog request

### Requirement: System shows effective configuration options
System SHALL display the configuration options returned by a server advertising `system-configuration` in their corresponding tabs. Each row SHALL show the option name, running value and source badge. Backend options SHALL identify their backend. The UI SHALL preserve API masking and render values as text.

#### Scenario: Display a configuration snapshot
- **WHEN** the response contains options from `default`, `managed`, `config:<path>`, `env` and `cli`
- **THEN** each row shows the corresponding badge using `config` for an explicit file and provides its path as source detail
- **AND** the user can distinguish options with the same key on different backends

#### Scenario: Server does not advertise configuration reads
- **WHEN** System opens on a compatible server without `system-configuration`
- **THEN** it displays its existing service information without requesting the configuration snapshot or source history

### Requirement: System organizes configuration into tabs
The System page SHALL show System, Server, Workspace and Backends tabs in that order and a tab for each additional top-level configuration section present in the snapshot. When the server advertises `integrations`, the System page SHALL show Integrations immediately after Backends, independently of the configuration snapshot. When both Integrations and Memory are visible, Memory SHALL immediately follow Integrations. System SHALL be the default tab and show the runtime overview with read-only running settings. Each additional configuration tab SHALL start with a short description maintained in the WebUI and use the existing option rows and edit dialog, except the Backends tab, which shows a backend list with the selected backend's settings detail instead of one flat configuration page. Integrations SHALL display its catalog and the dedicated settings editor for the selected entry. The Memory tab SHALL also appear when the server advertises `memory` independently of the configuration snapshot.

#### Scenario: Browse an additional section
- **WHEN** the configuration snapshot includes logging, storage, and disk_skills options
- **THEN** Logging, Storage, and Disk_skills appear after Backends
- **AND** selecting each tab shows its description and configuration rows
- **AND** supported options remain manageable through existing controls

#### Scenario: Use tabs with a keyboard
- **WHEN** the user navigates and activates a tab using the keyboard
- **THEN** the selected tab and its panel are identifiable to assistive technology and focus remains visible

#### Scenario: Capabilities vary by deployment

- **WHEN** the server advertises Memory without configuration support
- **THEN** the Memory tab shows the supported statistics and viewer
- **AND** when only the Memory configuration section is present, the tab shows the settings without making Memory API requests

#### Scenario: Open Integrations from System
- **WHEN** the server advertises integrations and Memory is visible
- **THEN** Backends, Integrations, and Memory appear consecutively in that order
- **AND** selecting Integrations opens the catalog within System at `#/system#integrations`

#### Scenario: Integrations without configuration support
- **WHEN** the server advertises integrations without system configuration support
- **THEN** Integrations appears immediately after Backends and its catalog and selected editor can be used

#### Scenario: Unavailable Integrations tab
- **WHEN** the server does not advertise integrations and the user opens `#/system#integrations` or `#/system/integrations/<id>`
- **THEN** the default System tab is selected, the Integrations tab is hidden, and no integration catalog request is sent

### Requirement: The Backends tab presents a backend list with a settings detail

The Backends tab SHALL show a list of the configured backends on the left and the selected backend's settings in the remaining space. Each list entry SHALL show the backend's name and its enabled state, and the list SHALL scroll and offer filtering so it stays usable with many entries. Selecting an entry SHALL make that backend the selection, and `#/system/backends/<id>` SHALL open this tab with that backend selected.

#### Scenario: Select a backend

- **WHEN** the user selects a backend in the list
- **THEN** the remaining space shows that backend's settings
- **AND** the address is `#/system/backends/<id>` so the selection can be linked and reloaded

#### Scenario: Deep link to a backend

- **WHEN** the user opens `#/system/backends/<id>` for a configured backend
- **THEN** the Backends tab shows the list with that backend selected and its detail loaded

#### Scenario: The route names an unknown backend

- **WHEN** the route names an id that is not in the list
- **THEN** the tab explains that the backend was not found and keeps the list usable

#### Scenario: Nothing is selected

- **WHEN** the Backends tab opens without a selection
- **THEN** the remaining space prompts the user to select a backend and shows no settings

#### Scenario: Many backends

- **WHEN** the entries exceed the available list space
- **THEN** the list scrolls within the tab
- **AND** the filter narrows the visible entries and clearing it restores the full list

#### Scenario: A startup check disables a backend

- **WHEN** a backend is omitted from the runtime backend list and the configuration snapshot includes its startup disablement and settings
- **THEN** the list shows the backend and its detail shows the safe reason and its available settings

### Requirement: The selected backend's detail keeps readiness and model catalog

The selected backend's view SHALL keep the existing readiness check and refreshable available-models catalog with their current behavior, alongside its settings. It SHALL identify the backend by its identifier and kind so the settings rows remain attributable.

#### Scenario: Check and browse models for the selected backend

- **WHEN** a user selects a backend that supports the model catalog
- **THEN** the detail runs the readiness check and shows the catalog with its refresh action and loading, empty and error states as before
- **AND** the settings remain available in the same view

#### Scenario: The backend does not support the catalog

- **WHEN** the server or backend does not advertise catalog support
- **THEN** the detail keeps its readiness check and settings and issues no catalog request

### Requirement: Backend settings are grouped into titled sections

The selected backend's settings SHALL be arranged under titled sections maintained in the WebUI per backend kind, with rarely changed fields in an Advanced section that is collapsed by default. Every field SHALL keep the existing option row presentation and edit dialog, including pending, override and restart behavior.

#### Scenario: Grouped fields

- **WHEN** a backend is selected
- **THEN** its fields appear under the titled sections for its kind in a stable order

#### Scenario: Advanced fields are hidden until expanded

- **WHEN** the detail loads
- **THEN** the Advanced section is collapsed by default and its fields become visible and editable through the existing controls after it is expanded by keyboard or pointer

#### Scenario: A field has no assigned section

- **WHEN** the server returns a field the WebUI has no section for
- **THEN** the field appears in the Advanced section with its existing row and edit control

### Requirement: The Backends tab adds backends of any kind

With managed editing available, the Backends tab SHALL offer an Add action on the list that stages a new backend in one revision-checked write: an unused id, a kind, and that kind's settings. The openrouter kind SHALL be offered only when the server advertises `openrouter-backend`; the opencode kind SHALL be offered only when the server advertises `opencode-backend`. Validation, conflict and read-only outcomes SHALL use the existing managed editing flows.

#### Scenario: Add a backend

- **WHEN** the operator supplies an unused id, a kind and that kind's settings and confirms
- **THEN** System stages one backend entry with the current managed revision
- **AND** the new backend appears in the list with its pending settings and the restart notice
- **AND** after restart the backend appears in the running backend list

#### Scenario: A credential kind needs a key

- **WHEN** the chosen kind is reflection, openrouter or opencode
- **THEN** the form collects a write-only direct API key or an environment variable reference and stages it with the rest of the entry

#### Scenario: An existing backend uses the proposed id

- **WHEN** the proposed id is used by a running or pending backend
- **THEN** System requires a different id and preserves the existing entry

#### Scenario: The settings are invalid

- **WHEN** the server rejects the submission
- **THEN** the form keeps the entered values and reports the problem beside the offending field

#### Scenario: The connected server does not support OpenRouter

- **WHEN** the server does not advertise `openrouter-backend`
- **THEN** the kind picker omits the openrouter kind

#### Scenario: The connected server does not support OpenCode

- **WHEN** the server does not advertise `opencode-backend`
- **THEN** the kind picker omits the opencode kind

### Requirement: The Backends tab removes backends

The list SHALL offer a confirmed Remove action per backend. Confirmation SHALL name the backend and explain that removal stages the backend's managed settings for removal and takes effect after restart. Backends supplied by built-in defaults or configuration files cannot be removed that way; the dialog SHALL say so and keep the enabled switch as the way to disable them. Confirming SHALL stage the removal in one revision-checked write through the existing managed editing flows.

#### Scenario: Remove a backend added through managed settings

- **WHEN** the user confirms removal of a backend whose entry only the managed layer supplies
- **THEN** System stages the removal with the current managed revision
- **AND** the entry shows its pending removals and the restart notice
- **AND** after restart the backend is absent unless a higher-priority source supplies it

#### Scenario: Another source supplies the backend

- **WHEN** built-in defaults or a configuration file supply the backend
- **THEN** the dialog explains that removing its managed settings will not remove the backend and that disabling it is the alternative
- **AND** confirming removes only the managed settings and the backend remains configured from that source

#### Scenario: The user cancels

- **WHEN** the user cancels the confirmation
- **THEN** no removal is staged and the list and detail are unchanged

### Requirement: System Memory shows the running store and its statistics

Memory SHALL show the running storage location and size together and use the existing configuration controls for a supported path option. It SHALL show total and deleted entry counts, counts for every scope and by project ID, and last write time. It SHALL identify unavailable values and distinguish loading, errors, and an empty store. System Refresh SHALL reload Memory data while preserving the active tab and filters.

#### Scenario: Location change is pending

- **WHEN** a user stages a new path while the server still uses the old database
- **THEN** the configuration row shows the pending value and restart state
- **AND** size and statistics continue to describe the running store

#### Scenario: The store has zero entries

- **WHEN** statistics report zero entries and a null last write time
- **THEN** the tab shows the reported zero counts, an empty project breakdown, and that no write has occurred

### Requirement: System Memory supports browsing and full-text search

Memory SHALL list entries across the permitted store with opaque pagination and show each row's scope, binding ID when present, and creation, update, and applicable deletion timestamps. It SHALL offer plain-text search and an Include deleted switch, off by default. With `memory-scope-filter`, it SHALL offer a scope kind and opaque binding ID filter that applies to list and search. Otherwise it SHALL indicate that exact filters are unavailable.

#### Scenario: Browse, filter, and search

- **WHEN** the user selects a workspace, project, agent, or user binding
- **THEN** the list starts again from the first page and shows only entries matching that kind and ID, subject to the deletion setting
- **AND** submitting a nonblank search uses the same filter and deletion setting and shows bounded, ranked results without a load-more control
- **AND** clearing the search returns to the first list page with the current filters

#### Scenario: Read failure

- **WHEN** statistics, list, search, or entry details fail to load
- **THEN** the UI shows an error and allows retry while any independently available Memory content remains usable

### Requirement: System Memory shows entry details and allows soft deletion

Opening a row SHALL display its full text and structured metadata as inert text, along with scope, timestamps, and available source IDs. Mark as deleted SHALL be the sole entry mutation exposed in the viewer and SHALL require confirmation for a live entry. After success the viewer SHALL refresh the current results and statistics. Deleted entries SHALL remain inspectable when included.

#### Scenario: Mark a live entry as deleted

- **WHEN** the user confirms deletion and the API succeeds
- **THEN** the entry is removed from default results and remains visible with its deletion time when Include deleted is on
- **AND** refreshed statistics reflect the delete and the viewer offers no further mutation for the deleted entry

#### Scenario: Deletion fails or is cancelled

- **WHEN** deletion is rejected or cancelled
- **THEN** the viewer retains the entry
- **AND** on failure it reports the error without portraying the entry as deleted

### Requirement: System explains how configuration is read
The System tab SHALL display the server's startup source list from lowest to highest priority with each available location and whether startup read the file or applied the layer. It SHALL show the managed file path when supplied and explain that the system rewrites the file, each later source overrides earlier sources for the options it sets, and environment and CLI values are excluded from managed saves.

#### Scenario: Inspect startup sources
- **WHEN** the source list includes an unread managed file and multiple explicit files
- **THEN** the list preserves server order and shows each file's path and read status, including the intended path of the unread managed file

#### Scenario: Source history is unavailable
- **WHEN** a supported configuration sources request fails
- **THEN** System reports that source history is unavailable and continues to show available runtime information and settings

### Requirement: Backends tab edits startup enablement

When the API returns a backend's `enabled` option, System SHALL show it in that backend's settings detail and offer a labelled boolean switch in its configuration editor when managed editing is available. The option's running value, pending change, and override indicator SHALL use the existing configuration flows. The runtime reason SHALL remain visible alongside the setting whenever the server supplies it.

#### Scenario: Disable a backend through System

- **WHEN** a user opens the editor for an enabled backend, turns the switch off and saves
- **THEN** the UI sends `enabled: false` for the selected ID with the current strong revision
- **AND** the row shows the running value, pending value and restart notice returned by the API

#### Scenario: Re-enable a backend with a runtime reason

- **WHEN** the server exposes an editable `enabled: false` and a disablement reason
- **THEN** the user can stage `enabled: true` for that ID using the switch
- **AND** the running disablement reason stays visible until the startup snapshot changes

#### Scenario: Backend is configured-enabled but unavailable

- **WHEN** a backend has a configured value of `true` and the server reports a failed startup prerequisite
- **THEN** the UI displays the boolean as enabled and also displays the runtime reason

#### Scenario: Managed editing is unavailable

- **WHEN** the server supplies the option but editing is unavailable
- **THEN** System shows its running value without an edit control

### Requirement: System tabs show configuration change indicators
A configuration tab SHALL show a visible status dot before its label and expose the status to assistive technology when any of its options is pending or shown as overridden. The restart notice SHALL appear above the tab list and count pending options across all sections.

#### Scenario: An inactive tab has a pending removal
- **WHEN** the user views System and Workspace has a pending removal
- **THEN** Workspace shows a dot before its label and the restart notice counts the removal

#### Scenario: An inactive tab has an overridden option
- **WHEN** an option is shown as overridden after a save or reload
- **THEN** its tab shows a dot before its label even while another tab is selected

### Requirement: System offers Refresh in the page header
System SHALL offer Refresh as an icon button on the right side of the page header with an accessible name and a tooltip available on focus and hover.

#### Scenario: Refresh a configuration tab
- **WHEN** the user activates Refresh while viewing a configuration tab
- **THEN** System reloads its supported data, including configuration and startup sources, while keeping the selected tab if available

### Requirement: System shows overrides and pending changes
A row SHALL mark staged changes, show the running and pending values, and indicate that staged settings take effect after restart subject to source precedence. System SHALL display a notice with the number of options reported as pending.

#### Scenario: A stored setting is overridden
- **WHEN** a write reports `overridden_by` or a reloaded row has a stored pending value with an explicit file, environment or CLI as its winning source
- **THEN** the row identifies the override source and explains that it takes precedence over the stored value

#### Scenario: Pending removal or masked change
- **WHEN** the server includes `pending_value` as null for a removal or returns the same mask for distinct running and pending secrets
- **THEN** the row shows a pending removal or a masked pending change, respectively
- **AND** each option counts once in the restart notice

#### Scenario: No pending changes
- **WHEN** the snapshot contains no pending option
- **THEN** System omits the restart notice

### Requirement: Eligible options can be edited individually
System SHALL expose a labelled edit icon for each option with a supported scalar editor and write access. Activating it SHALL open a keyboard-operable dialog for that option with a labelled text field, numeric field or switch, and optional help. The dialog SHALL support Reset to default by sending null as the option value.

#### Scenario: Choose the editor
- **WHEN** the user opens an eligible option
- **THEN** the editor uses the API type when available or infers the type from the default value
- **AND** list, structured and unsupported options remain visible without edit controls

#### Scenario: Edit a secret
- **WHEN** the user opens an editable secret or a credential-bearing value has been masked
- **THEN** the write-only field starts empty and never receives the running value, stored value or mask as input
- **AND** saving the still-empty field does not replace the saved value

#### Scenario: Save or reset one option
- **WHEN** the user submits a value or chooses Reset to default
- **THEN** the UI sends one managed option in `PATCH /v1/system/config` with the corresponding strong revision in `If-Match`
- **AND** it includes the backend ID when targeting a backend option
- **AND** a reset explains that a higher-priority source can still supply the running value

### Requirement: System handles managed option save results
System SHALL close the dialog on success and refresh the displayed option and restart notice. It SHALL keep the dialog open on validation and revision errors and identify the outcome beside the edited field or within the dialog.

#### Scenario: Validation fails
- **WHEN** PATCH returns `400 validation_error`
- **THEN** safe validation information appears by the field and the user can revise the input

#### Scenario: Managed configuration changed concurrently
- **WHEN** PATCH returns `412 config_conflict`
- **THEN** the dialog explains the conflict and reloads the latest values and ETag
- **AND** submitting again requires an explicit user action after the reload

#### Scenario: Successful save
- **WHEN** PATCH succeeds
- **THEN** the dialog closes and the row reflects the saved and running values, override and pending state reported by the API
- **AND** a no-op does not add a pending change

### Requirement: System explains read-only configuration
System SHALL display available configuration values and explain when editing is unavailable. It SHALL withhold edit controls when write support or a usable revision is absent, and when a write is rejected with `config_read_only`.

#### Scenario: Startup disabled managed writes
- **WHEN** a server advertising managed writes returns `403 config_read_only` for an edit
- **THEN** System explains that managed editing is read-only for this run and hides or disables further edit actions on that connection while System is open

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

On servers advertising skills, Agent create/edit forms SHALL offer labelled multiple selection with Skill names and descriptions and access to all list pages. With `skill-references`, the selection SHALL use qualified references from the managed list and supported Skill catalogs, show scope for namesakes, and submit `skill_refs`. With only the legacy capability, it SHALL use managed IDs and `skill_ids`. Edit selections SHALL initialize from saved attachments. Selections SHALL preserve retained order across pagination and retries. Editing SHALL send attachments only when the selection changes.

#### Scenario: Select across pages
- **WHEN** a user selects managed and disk Skills from different pages on a qualified server and saves a new agent
- **THEN** every selected reference is submitted once in selection order

#### Scenario: Detach all
- **WHEN** a user clears all existing attachments and saves an active agent
- **THEN** the patch sends an empty attachment array in the field supported by the server

#### Scenario: Preserve attachments during unrelated edits
- **WHEN** a user edits other agent settings while Skill pages are loading, unavailable, or only partly loaded
- **THEN** the patch omits attachment fields and existing attachments remain intact

#### Scenario: A selected Skill disappears
- **WHEN** refresh or saving reports that a selected Skill is missing
- **THEN** the form retains the selection and other draft values, shows the failure, and supports refresh and explicit removal of the unavailable reference

#### Scenario: Archived agents
- **WHEN** an archived agent appears in Agents
- **THEN** its existing read-only behavior applies to Skill attachments as well

#### Scenario: Select among same-name definitions
- **WHEN** an eligible managed, workspace, and project definition share a name
- **THEN** the picker labels their scopes and permits selecting their distinct paths

#### Scenario: Attach a Skill from a registered project

- **WHEN** an eligible Skill from a registered project is available through the contextual catalog
- **THEN** the picker shows its project name and offers its qualified reference
- **AND** the picker shows one option per reference when multiple catalogs return that reference

#### Scenario: Project Skill eligibility follows the agent scope

- **WHEN** an agent is scoped to the active workspace
- **THEN** the picker offers project Skills from that workspace and follows the existing workspace eligibility rules for other disk Skills
- **AND** a global agent can also select eligible project Skills from the active workspace

#### Scenario: Attach and reopen a built-in Skill

- **WHEN** a supporting server offers a built-in Skill to a global or workspace-bound agent
- **THEN** the picker shows its name, description, and Built-in origin, including when there is a same-name user Skill
- **AND** saving and reopening the agent preserves the selection and displays its origin

### Requirement: New agents start with Skill defaults

In the Agent create form, the WebUI SHALL preselect every attachable Built-in and System Skill available through supported catalogs. With Workspace scope selected, it SHALL also preselect attachable Skills belonging to the selected workspace and its projects. With Global scope selected, only Built-in and System Skills SHALL be selected automatically.

#### Scenario: Create a global agent with defaults

- **WHEN** the user opens a new agent draft and the supported Skill catalogs load successfully
- **THEN** all Built-in and System Skills are selected, including entries from later pages and distinct references for namesakes
- **AND** workspace and project options remain available for manual selection under the existing eligibility rules
- **AND** saving submits the selected references or legacy managed IDs through the existing Agent create request

#### Scenario: Choose Workspace scope

- **WHEN** the user switches a new draft from Global to Workspace scope
- **THEN** eligible Skills from the selected workspace and its projects are preselected in addition to the Built-in and System defaults
- **AND** the WebUI submits a reference shared by multiple catalogs at most once

#### Scenario: Resolve Skill defaults before creating an agent

- **WHEN** the supported catalogs are still loading pages required to determine Skill defaults
- **THEN** the create form shows loading and waits to save until those requests finish
- **WHEN** a required catalog request fails
- **THEN** the form identifies the incomplete defaults, retains the draft, and allows retry or saving with the selections already shown

#### Scenario: Create on a server with legacy Skill selection

- **WHEN** the server advertises Skills without qualified references
- **THEN** the form preselects the managed System Skills by ID using the legacy selection field
- **AND** the form uses the existing capability checks for catalog requests and controls

### Requirement: Manual Skill choices survive workspace changes

The Agent create form SHALL remember manual inclusion and exclusion by attachment identity for the life of the draft. Scope changes SHALL update automatic scoped defaults, while catalog loading, retries and scope changes SHALL preserve manual choices. Existing attachment eligibility SHALL govern which references can be saved.

#### Scenario: Return to Global after customizing a workspace draft

- **GIVEN** a workspace draft has an automatically selected project Skill, a manually deselected workspace Skill and a manually selected Skill eligible for a global agent
- **WHEN** the user switches to Global
- **THEN** the untouched project default is dropped and the manual selection and exclusion are retained
- **WHEN** the user switches back to Workspace
- **THEN** the untouched project default returns and the explicitly deselected workspace Skill stays unchecked

#### Scenario: A manual selection becomes ineligible

- **WHEN** a workspace change makes a manually selected Skill ineligible
- **THEN** the form retains that choice in the draft, allows its removal, and applies the existing scope validation to saving
- **AND** returning to an eligible scope restores the choice without requiring the user to select it again

### Requirement: Agent forms offer bulk Skill selection

The Agent create and edit forms SHALL provide keyboard-operable Select all and Clear controls for Skills. Select all SHALL select all attachable catalog options for the current scope, including options on later pages. Clear SHALL remove every selected attachment. Both actions SHALL apply independently of Skill source filters and SHALL count as manual actions in a create draft.

#### Scenario: Select all with a Skill source filter active

- **WHEN** the user filters to Built-in Skills and activates Select all
- **THEN** the form selects all attachable Skill options, including other sources and options from later pages, while retaining the source filter
- **AND** existing selections keep their order and each additional attachment is selected once

#### Scenario: Clear a filtered selection

- **WHEN** the user activates Clear while some selected Skills are hidden by a filter
- **THEN** the selection is empty, including hidden or unavailable attachments
- **AND** a later scope change or catalog retry preserves the explicit exclusions for the cleared choices

#### Scenario: Select all encounters an incomplete catalog

- **WHEN** a catalog page needed for Select all fails to load
- **THEN** the form keeps the previous selection and offers a retry

#### Scenario: Open edit with catalog entries absent from the saved selection

- **WHEN** a user opens an existing agent while catalogs load or additional entries arrive
- **THEN** the form shows the saved Skill selection and leaves other entries unchecked until the user selects them
- **AND** changing unrelated settings omits the attachment fields from the patch

### Requirement: New agents enable capability-gated tool defaults

When the server advertises `agent-memory-tools`, the Agent create form SHALL select the four memory permissions by default unless overridden by an inherited role. When it advertises `agent-system-information`, the create form SHALL enable system information tools by default. The editor SHALL submit the corresponding versioned fields, preserving inheritance through sparse overrides. Edit forms SHALL initialize from the saved values instead.

#### Scenario: Create with memory tool defaults

- **WHEN** the user opens a new agent draft without a role on a server advertising memory tools
- **THEN** read, add, update and delete are selected and the saved effective settings reflect them
- **AND** the user can deselect any of them before saving

#### Scenario: Create with system information defaults

- **WHEN** the user opens a new agent draft on a server advertising system information tools
- **THEN** the system information opt-in is enabled and the create request includes it

#### Scenario: Edit keeps saved tool choices

- **WHEN** the user opens an existing agent
- **THEN** memory permissions and the system information opt-in use the saved values rather than create defaults

#### Scenario: Existing controls follow the consolidated permission
- **WHEN** the operator saves an agent or role through the existing editors
- **THEN** one read choice controls listing, search and direct reading and the request sends neither search nor list permission keys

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

### Requirement: Browse disk Skills separately on the Skills screen

When `disk-skills` is advertised, the Skills screen SHALL show a separate Disk Skills section. Each entry SHALL show its name, description when present, scope, source, and a visible Read-only label. The disk section SHALL support loading, retry, an empty state, and loading further pages independently of managed Skills.

#### Scenario: Catalog contains a managed Skill namesake

- **WHEN** the managed list and disk catalog both contain a Skill with the same name
- **THEN** each appears in its respective section
- **AND** disk rows have no edit or delete controls and can be selected as attachments when the server provides an eligible qualified reference
- **AND** the managed row retains its normal actions

#### Scenario: Catalog is empty or fails to load

- **WHEN** the disk catalog is empty or its request fails
- **THEN** the disk section shows the applicable empty state or retry control
- **AND** the managed section remains usable

#### Scenario: Server does not advertise the disk catalog

- **WHEN** the server advertises `skills` without `disk-skills`
- **THEN** the Skills screen shows only the managed section and makes no disk catalog request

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

### Requirement: Manage projects in the active workspace

The Projects page SHALL list projects in the active workspace with cursor-based pagination and show each name and optional directory. Users SHALL be able to create and edit them through labelled fields for name and optional workspace-relative directory. Listing SHALL distinguish loading, empty, and failure states and allow retry.

#### Scenario: Browse multiple project pages

- **WHEN** projects span multiple pages
- **THEN** the user can load subsequent pages without duplicate records and retry a failed page request

#### Scenario: Create or edit a project

- **WHEN** the user saves a valid name and leaves the directory blank, supplies a relative directory, or clears a previously saved directory
- **THEN** the list reflects the name and optional directory returned by the server after success

#### Scenario: Project save fails

- **WHEN** the API rejects an invalid directory, a duplicate name, or another project edit
- **THEN** the form retains the draft and displays the API problem so the user can correct it

### Requirement: Confirm project deletion

The UI SHALL ask for confirmation naming the project before sending a delete request. It SHALL remove the project after a successful response and retain it on failure. For `project_in_use`, it SHALL explain that associated sessions prevent deletion.

#### Scenario: Cancel or confirm deletion

- **WHEN** the user cancels deletion
- **THEN** no delete request is sent
- **AND** confirming a later attempt sends one request and updates the list after success

#### Scenario: A project still has sessions

- **WHEN** deletion returns `project_in_use`
- **THEN** the project remains visible and the UI explains why it could not be deleted

### Requirement: Choose an optional project for a new chat

On servers advertising `projects` with an active workspace, New chat SHALL offer an optional project picker that provides access to all project pages. It SHALL default to No project unless the route supplies a project, in which case that project SHALL be selected. A route-supplied project SHALL be resolved across project pages. A project loading failure SHALL allow retry and a projectless submission. A selection from a previous workspace SHALL be cleared on workspace change, and an unresolvable route-supplied project SHALL fall back to No project.

#### Scenario: Create a chat in a project

- **WHEN** the user selects an active agent and a project from the active workspace and submits
- **THEN** the request includes the selected `agent_id` and `project_id`
- **AND** the UI opens the returned session

#### Scenario: Create a projectless chat

- **WHEN** the user submits with No project or the server lacks project support
- **THEN** the request omits `project_id`

#### Scenario: Project is deleted before submission

- **WHEN** session creation returns `project_not_found`
- **THEN** New chat shows the failure, refreshes the project choices, and clears the rejected selection while retaining the chosen agent

#### Scenario: Open New chat from a project heading

- **WHEN** the user activates the plus action beside a project in the session sidebar
- **THEN** the same New chat form opens with the project picker set to that project
- **AND** the agent picker and other form controls follow their existing behavior

#### Scenario: Reload a preselected project

- **WHEN** the user reloads the New chat route that names a project in the active workspace
- **THEN** the project picker still selects that project
- **AND** submitting includes its `project_id`

#### Scenario: Preselected project is on a later project page

- **WHEN** the route names a project that is not on the first project page
- **THEN** New chat loads further project pages until it resolves that project
- **AND** the picker selects it

#### Scenario: Preselected project is unavailable

- **WHEN** the route names a project that is absent from the active workspace after all project pages load
- **THEN** New chat clears the preselection and shows No project
- **AND** the form remains usable without sending that `project_id`

### Requirement: Show a session's project

The conversation header SHALL link the resolved project chip to its project page, keeping the Project tooltip and no visible prefix. Linked task icons SHALL follow the project and precede the existing panel toggle. Offer the toggle when session-panel and an eligible tab are available. Missing project details, projectless chats and older servers SHALL leave the conversation usable.

#### Scenario: Open a session after a project rename

- **WHEN** a session has a project and the API returns its renamed record
- **THEN** the header shows the current name and the session retains its project association

#### Scenario: The project cannot be resolved

- **WHEN** the session identifies a project but the UI cannot resolve its name
- **THEN** the header indicates that project information is unavailable and the user can continue the session

#### Scenario: Identify the project without a label

- **WHEN** the header shows a resolved project name
- **THEN** it omits a visible "Project" prefix
- **AND** the project name reveals "Project" as its tooltip title

#### Scenario: Open the project board from the header

- **WHEN** a session's project has its Kanban board enabled and the server supports boards and the session panel
- **THEN** the header shows a panel control after the project name
- **AND** activating it opens the panel on the session's stored tab or the first available tab

#### Scenario: The project board is unavailable

- **WHEN** the board is unavailable and no other panel tab is available, or the server does not support the session panel
- **THEN** the header shows no panel control
- **AND** the project name remains visible

#### Scenario: Close the panel from the header

- **WHEN** the panel is open and the user activates the panel control again
- **THEN** the panel closes and the session keeps its selected tab

### Requirement: Show Skill origins in the Skills browser

The Skills page SHALL identify managed Skills as Global and label disk definitions with their Built-in, Workspace, or Project origin and applicable scope. With `project-skill-catalog`, it SHALL show registered project Skills with the current project name. Project Skill browsing SHALL support pagination and retry independently of managed Skill editing.

#### Scenario: Same-name Skills have different origins

- **WHEN** a managed Skill and disk Skills from a workspace and two registered projects share a name
- **THEN** the page identifies the managed definition as Global, the workspace definition as Workspace, and each project definition by its own project name
- **AND** the registered project Skill entries are read-only

#### Scenario: The project directory changes

- **WHEN** a project is renamed, its directory changes, or it is deleted and the project catalog refreshes
- **THEN** the registered project Skill list reflects the refreshed catalog

#### Scenario: An older server only offers disk Skill metadata

- **WHEN** a server supplies `disk-skills` without the contextual catalog
- **THEN** disk entries continue to show the scope metadata and source supplied by the server

#### Scenario: Browse built-in Skills

- **WHEN** the server advertises `built-in-skills` and the user opens Skills
- **THEN** the browser requests built-in entries, shows their Built-in origin and Read-only status, and offers no edit or delete controls for them
- **AND** same-name user entries retain their own labels and actions

#### Scenario: Use a server without the built-in layer

- **WHEN** the server does not advertise `built-in-skills`
- **THEN** the browser and picker use the existing catalog requests

### Requirement: Agent settings offer a scope choice

On servers advertising `agent-scope`, Agent settings SHALL offer labelled Global and Workspace choices. Creation SHALL default to Global and editing SHALL display the saved scope. Workspace SHALL be available when there is an active workspace. The form SHALL submit the active workspace ID for Workspace, submit null when changing to Global, and omit scope from unrelated edits.

#### Scenario: Create and reopen a workspace agent
- **WHEN** the user selects Workspace, saves the agent, and reopens its settings
- **THEN** the saved agent is shown with Workspace selected

#### Scenario: Change a workspace agent to global
- **WHEN** the user edits a workspace agent, selects Global, and saves
- **THEN** the saved scope is Global and the agent remains selectable in the active workspace

#### Scenario: Connect without an active workspace
- **WHEN** the server advertises agent scope and reports no active workspace
- **THEN** the scope control offers Global and makes Workspace unavailable

#### Scenario: Connect to an older server
- **WHEN** the server supports agents without advertising agent scope
- **THEN** Agent settings retain their existing behavior and agent writes omit the workspace field

### Requirement: New chat offers only eligible active agents

New chat SHALL use the workspace-eligible agent list and exclude archived agents. A remembered agent SHALL be selectable only when its ID appears among the eligible active agents. When the workspace context changes, Agents and New chat SHALL discard agent results from the previous context and New chat SHALL clear any selection that is no longer eligible.

#### Scenario: Open the agent picker in another workspace
- **WHEN** the user opens New chat in a workspace different from the previously selected agent's workspace
- **THEN** that agent cannot be selected or submitted and global active agents remain available

### Requirement: System overview shows running settings
When the server advertises `system-configuration` and returns a snapshot, the first System tab SHALL show its effective running values in a read-only view grouped by configuration section. Backend options SHALL identify their backend. The view SHALL render values as text and preserve API masking. Pending values and edit controls SHALL be confined to the configuration management tabs.

#### Scenario: Inspect settings with a staged change
- **WHEN** a user opens the first System tab and the snapshot contains an option with different running and pending values
- **THEN** the settings overview displays the running value without showing the pending value or offering an editor
- **AND** the corresponding management tab continues to show the running and pending values with its existing editing behavior

#### Scenario: Configuration reads are unsupported
- **WHEN** System opens on a server without `system-configuration`
- **THEN** the overview continues to display supported service information and inventory without requesting a configuration snapshot

### Requirement: Agent forms filter Skill options by source

Where the Agent create or edit form offers Skill attachments, it SHALL show compact, keyboard-operable controls above the list in this order: All, Built-in, System, Workspace, Project. The four source controls SHALL expose independent selected states. The form SHALL show every eligible option by default. All SHALL clear the source selections, and an empty selection SHALL show every eligible option.

#### Scenario: Filter by origin across all eligible scopes

- **GIVEN** the picker offers built-in, managed global, workspace, and project Skills
- **WHEN** the user enables a source filter
- **THEN** Built-in matches application-bundled Skills, System matches managed global Skills, Workspace matches workspace-origin Skills from every workspace already eligible in the form, and Project matches project-origin Skills from every project already eligible in the form
- **AND** Skills with the same name match according to their individual origins

#### Scenario: Combine and reset filters

- **WHEN** the user enables Workspace and Project
- **THEN** the list shows the union of the eligible workspace and project options
- **WHEN** the user presses All or turns off the last active source filter
- **THEN** all eligible options are visible and all four source filters are off

#### Scenario: Filtering preserves the attachment draft

- **WHEN** a filter hides an already selected Skill and the user selects another Skill and saves
- **THEN** the hidden Skill remains selected and is submitted in its original position alongside the newly selected Skill
- **AND** revisiting its source or pressing All before saving shows the retained selection

#### Scenario: An unavailable attachment has no known origin

- **WHEN** a saved attachment has no available source metadata
- **THEN** All shows the attachment with its existing fallback label and removal behavior
- **AND** filtering preserves the saved reference until the user explicitly removes it

#### Scenario: A matching Skill is on a later page

- **WHEN** a source is selected and more pages from a catalog supplying that source are available
- **THEN** the user can load further pages with the filter still active, even if no currently loaded option matches
- **AND** newly loaded options are filtered by the same selection

#### Scenario: Change only the source filters while editing

- **WHEN** a user changes source filters and saves an unrelated agent setting
- **THEN** the edit omits attachment fields
- **AND** reopening the form starts with All

### Requirement: Render an agent's structured questions in chat
On a server advertising `user-input`, the WebUI SHALL show one inline card per actionable request, identify it as from the agent, and present all questions and options in the supplied order. Each question SHALL offer labelled single-choice or multiple-choice controls as appropriate and a visible free-text field. Question text, option labels and descriptions SHALL render as literal text.

#### Scenario: An agent asks several questions together
- **WHEN** a request contains single-choice and multiple-choice questions
- **THEN** one card presents all the questions with their respective controls, descriptions when supplied, and a free-text answer field for each
- **AND** the fields and actions can be used with the keyboard

#### Scenario: Agent text resembles markup
- **WHEN** any display field contains markup or a URL
- **THEN** the card displays it literally without executing markup, creating links or loading assets

### Requirement: Answer or dismiss the entire request
The WebUI SHALL submit one answer per question using valid selections or nonblank free text. Dismiss SHALL require no answers. Ordinary submission or dismissal SHALL resolve the original turn's request. Branch submission SHALL leave it answerable. The card SHALL prevent duplicate actions during submission and preserve editable answers after a retryable failure while the request remains pending.

#### Scenario: Submit mixed answers
- **WHEN** the user selects options for one question and uses free text for another
- **THEN** Submit sends their answers together and the original turn continues without another chat message
- **AND** each answer includes exactly one answer type and meets its selection cardinality

#### Scenario: Decline a request
- **WHEN** the user chooses Dismiss with an incomplete form
- **THEN** the WebUI dismisses the entire request and the original turn continues with a declined outcome

#### Scenario: A submission loses a race
- **WHEN** a request has already been resolved or cancelled elsewhere
- **THEN** the WebUI refreshes the current session and shows the confirmed state without recording or presenting the attempted answer as accepted

#### Scenario: Submission fails while the request is still pending
- **WHEN** a submission fails and the request remains actionable
- **THEN** the WebUI reports the problem, keeps the draft answers and allows retry

### Requirement: Keep question outcomes in the transcript
A resolved card SHALL remain at the question's place in the transcript as read-only history. It SHALL show each question with the accepted option labels or free-text answer, or indicate that the whole request was dismissed. A recorded question closed by turn cancellation SHALL remain visible without answer controls. Displayed answers SHALL be literal text.

#### Scenario: Reopen a session after the turn has continued
- **WHEN** stored messages contain an original question call and a linked answer or dismissal
- **THEN** the transcript reconstructs one read-only card from those messages independently of stream replay

#### Scenario: The accepted answer arrives through another client
- **WHEN** a request resolves while the chat is open
- **THEN** its controls close and the card displays the persisted answer or dismissal when the linked result becomes available

### Requirement: Recover a session's waiting state
The WebUI SHALL show a distinct waiting-for-user indication in chat and session navigation and restore a pending card when the user opens or reloads the session. Repeated discovery or replay SHALL keep one actionable card per request. The waiting indication SHALL clear when the server confirms resolution or cancellation. Servers without `user-input` SHALL retain normal chat behavior without structured-input requests.

#### Scenario: Restore a request without replay
- **WHEN** a user opens or reloads a waiting session whose earlier events are unavailable
- **THEN** the pending request is available to answer or dismiss on the existing turn
- **AND** the normal composer remains disabled while the turn is active and Stop remains available

#### Scenario: Discovery and event replay overlap
- **WHEN** a pending request is discovered and then replayed in the event stream
- **THEN** one card is available and any current draft answers are preserved
- **AND** replay of a resolved request cannot reopen it

### Requirement: Agent forms offer the system information tools setting

The Agent create and edit forms SHALL offer a labeled system information tools toggle when the connected server advertises `agent-system-information`. The control SHALL describe the tools as read-only and scoped to the chat, default to off on creation, and reflect the saved value on edit. On unsupported servers the forms SHALL omit the control and field.

#### Scenario: An operator opts an Agent in and out
- **WHEN** a supporting server is connected and the operator saves an Agent with the toggle enabled, reopens it, and saves it disabled
- **THEN** the reopened form first shows the saved enabled state and the final save disables it

#### Scenario: An operator edits an Agent on an older server
- **WHEN** the connected server lacks the capability
- **THEN** the form omits the toggle and submits its other Agent fields as usual

### Requirement: Chat shows agent proposals as review cards

With `change-plan-review`, the chat SHALL show one card per reviewer-visible plan in its originating session. Each card SHALL identify the proposing agent by its available label or ID, show the plan state, and display the structured proposal and preview as inert text.

#### Scenario: Review a plan with linked items
- **WHEN** an agent submits a plan with new resources and existing references
- **THEN** the card appears during or after the submitting turn and shows the proposed additions, their names, scopes, relative directories and relationships
- **AND** agents show their backend, model or backend default, and attached Skills
- **AND** prompt and Skill content is readable via disclosure and cannot execute markup or trigger controls

#### Scenario: Preview a plan with known conflicts
- **WHEN** the server reports a conflict or a dependency skip
- **THEN** the card labels affected items as expected to be skipped and explains the safe reason
- **AND** it labels unavailable checks and describes the preview as subject to change before application

### Requirement: Reviewers explicitly decide stored plans in chat

A loaded pending card SHALL offer keyboard-operable Apply and Decline controls. Each decision SHALL originate from deliberate activation of the matching control and send a bodyless request for that plan ID. Chat messages, tool output, and stream events SHALL never trigger a decision. The card SHALL prevent duplicate decisions while its request is in flight.

#### Scenario: Another reviewer action or a lost response changes the record
- **WHEN** a request conflicts with the current lifecycle or the response is lost
- **THEN** the card fetches authoritative detail and presents the returned state before offering any applicable retry
- **AND** it sends no automatic decision retry

#### Scenario: A reviewer returns to an interrupted application
- **WHEN** a card loads with a recorded approval and an applying state
- **THEN** it shows Applying and offers an explicit Resume application action when the browser has no decision in flight
- **AND** it offers no decline action

### Requirement: Chat shows durable plan results

The card SHALL retain the proposal and display authoritative status after a decision. Applied cards SHALL show each item outcome and distinguish created items, conflicts, dependency skips, and failures. Declined cards SHALL remain visible with their declined status and no decision controls.

#### Scenario: Application completes with partial results
- **WHEN** application creates some items and other items conflict, are skipped due to dependencies or fail
- **THEN** the card calls out mixed results and shows each item's outcome, including any safe reason, missing dependency, resource ID or residual relative directory supplied by the API

#### Scenario: The reviewer returns to an older chat
- **WHEN** the reviewer opens or reloads a session with plan history
- **THEN** the chat restores cards from durable plan records, including declined and applied cards
- **AND** card recovery works when the submitting turn is over or retained events have expired

### Requirement: Pending plans are visible in conversation navigation

The chat and session list SHALL visibly and accessibly indicate when a session has at least one plan pending review for the signed-in viewer. The UI SHALL reconcile indicators with current API state and preserve ordinary chat and session navigation when plan reads fail.

#### Scenario: Plans arrive or are decided
- **WHEN** plans are submitted or decided in the open chat
- **THEN** the chat and session row indicators update without a page reload
- **AND** the pending indicator clears only when no plan in that session still awaits review

#### Scenario: The reviewer returns to a session list
- **WHEN** the app loads or regains focus and a loaded session has a pending plan
- **THEN** its row shows the indication even if the session was never opened in this browser

### Requirement: Applied change plans remain browsable after chat ends

The WebUI SHALL offer a read-only Applied change plans list using reviewer-scoped paginated API results. Applied detail SHALL show the proposer, approver and approval time, the submitted proposal, and all recorded item outcomes and effects.

#### Scenario: The originating session was deleted
- **WHEN** a reviewer opens an applied plan whose source session was deleted
- **THEN** its audit remains available from the list or a direct detail URL without requiring the source session to load

### Requirement: Enhanced plan review follows server capability

The WebUI SHALL gate enhanced review requests, chat controls, pending indicators and history navigation on `change-plan-review`.

#### Scenario: Connect to an older server
- **WHEN** the server omits `change-plan-review`
- **THEN** the WebUI issues no enhanced plan requests and ordinary chat remains usable

### Requirement: Discover commands in the chat composer
For a session on a server advertising `session-commands`, a single leading slash SHALL open a keyboard-accessible list of that session's effective commands. The list SHALL filter by command-name prefix as the user types and display each command's kind icon, name, source layer, and any available description and argument hint.

#### Scenario: Find a scoped or nested command
- **WHEN** a user types `/team/r` and the matching effective command appears on a later catalog page
- **THEN** the menu includes `/team/review` with its effective source and metadata
- **AND** switching sessions replaces the menu data with the new session's catalog

#### Scenario: Complete a command using the keyboard
- **WHEN** the menu is open and the user moves the active option with the arrow keys and confirms it with Enter or Tab
- **THEN** the composer fills in that command and leaves focus in the input for editing, adding arguments, or explicitly sending
- **AND** pointer selection behaves the same way

#### Scenario: Leave command completion
- **WHEN** the user presses Escape, starts entering arguments, or types a second leading slash
- **THEN** the list closes without changing the draft
- **AND** ordinary text entry, Shift+Enter, and input-method composition retain their existing behavior

#### Scenario: Catalog unavailable
- **WHEN** the server advertises commands but catalog loading fails
- **THEN** the menu shows an accessible loading error and the composer still accepts text and known command lines

### Requirement: Submit slash input with session command semantics
On a command-capable server the composer SHALL submit text using the command-aware API. It SHALL handle ordinary turns, template turns, and system invocation receipts according to their response types. On servers without the capability it SHALL use existing literal turn submission.

#### Scenario: Send a template or system command
- **WHEN** the user sends a template or system command
- **THEN** a template receipt starts normal turn tracking, and a system receipt starts outcome tracking without creating a user message or displaying turn cancellation controls for the action
- **AND** the composer uses ordinary-message backend overrides only for ordinary turns

#### Scenario: Send a literal leading slash
- **WHEN** the user submits `//team/review` on a command-capable server
- **THEN** the ordinary message shows `/team/review` while sending and after persistence
- **AND** bare slash, slash followed by whitespace, and text with a slash elsewhere retain ordinary-message semantics

#### Scenario: Command rejected
- **WHEN** admission rejects an unknown command, invalid arguments, or a conflicting action
- **THEN** the UI shows the returned problem and keeps the draft editable
- **AND** the rejected input appears as no transcript entry

### Requirement: Distinguish commands in the transcript
Command rows SHALL display a source label with the invocation name and layer. System and template commands SHALL use a matching sheet-and-slash icon pair in the existing message icon style. The system sheet SHALL be blank apart from the slash, the template sheet SHALL include text lines, and both SHALL have a kind-specific tooltip and accessible name.

#### Scenario: Commands among ordinary messages
- **WHEN** a user reads a session containing ordinary messages, a system action, and a template command
- **THEN** the transcript shows each system action once at admission, and each template command once in place of its linked user message
- **AND** command rows retain their stored source when the effective catalog changes

### Requirement: Show system command outcomes
The transcript SHALL show admitted system actions with their invocation name and running, done, or failed state. It SHALL recover outcomes from durable history, reconcile live updates by invocation ID, and present the available command-specific result or safe failure detail.

#### Scenario: Compaction progresses or fails
- **WHEN** an admitted compaction changes state
- **THEN** the same row updates from running to done or failed and shows the returned compaction outcome, including a distinct no-op result when supplied

#### Scenario: Read search or help outcomes
- **WHEN** a search or help action completes
- **THEN** the UI displays authorized search hits with their sources and excerpts, or the help command list
- **AND** the UI distinguishes empty search results from unavailable or failed results and renders all returned text literally

#### Scenario: Reload or reconnect
- **WHEN** the user reloads, receives a repeated event, or reconnects after replay expires
- **THEN** paginated durable history restores the invocation and current state in the same transcript position without duplicate rows

### Requirement: Expand a submitted template command
The transcript SHALL show the original template command line by default. An accessible in-place disclosure SHALL show the stored prompt as literal text, bolding inserted arguments and showing `<default>` at recorded argument positions when the template was invoked without arguments.

#### Scenario: Inspect a multiline template after reload
- **WHEN** a user expands a template command submitted with quoted or multiline arguments
- **THEN** the view preserves the stored prompt text and line breaks and bolds only the inserted argument spans
- **AND** the collapsed line retains the submitted spelling, spacing, and quoting

#### Scenario: Inspect a template invoked without arguments
- **WHEN** the user expands a template command submitted without arguments
- **THEN** `<default>` appears at each placeholder or at the append position for a template that takes arguments without placeholders

#### Scenario: Older template history
- **WHEN** a stored template message has provenance but lacks display metadata
- **THEN** the collapsed row shows the recorded slash name and source and the disclosure shows the stored prompt without inferred annotations

### Requirement: Stop command history pagination on a repeated cursor

The WebUI SHALL stop a command history load before requesting a continuation cursor already used in that load. It SHALL show the command history load error and offer a retry from the first page.

#### Scenario: A continuation cursor repeats during a load

- **WHEN** a command history page returns a continuation cursor already used during that load
- **THEN** the WebUI stops fetching pages for the load and shows the command history error with the retry action
- **AND** any previously loaded history and live command updates remain visible

#### Scenario: Retry after a repeated cursor

- **WHEN** the user retries the load and the server returns pages with distinct continuation cursors followed by a final page
- **THEN** the WebUI loads the history starting from the first page, renders the completed result, and clears the history error

### Requirement: Open event streams with fresh HTTP responses

The WebUI SHALL bypass the browser HTTP cache when opening an SSE connection, including reconnects and recovery after expired replay.

#### Scenario: A browser has cached an expired session replay response

- **WHEN** the WebUI opens the session event stream without a replay cursor
- **THEN** the browser requests a fresh response from the server
- **AND** the cached expiry response does not trigger another command history refresh

### Requirement: Respect the chat reader's scroll position

Chat SHALL start with auto-scroll enabled and follow rendered transcript growth in the page content region. When the user scrolls away from the bottom, chat SHALL pause auto-scroll and keep the current reading position as updates arrive. A manual return to the bottom SHALL resume auto-scroll and clear the divider and down arrow. A green or gray status dot SHALL indicate enabled or paused auto-scroll respectively, with an accessible text equivalent.

#### Scenario: Scroll up during a streaming reply

- **GIVEN** the transcript is following a live reply at the bottom
- **WHEN** the user scrolls up and further text or reasoning arrives
- **THEN** the current reading position stays in view as the reply continues growing below
- **AND** the auto-scroll status changes to gray with an accessible paused label

#### Scenario: Return to the bottom manually

- **GIVEN** auto-scroll is paused
- **WHEN** the user manually reaches the bottom
- **THEN** the divider and down arrow disappear and the status changes to green with an accessible enabled label
- **AND** further transcript growth follows the bottom again

#### Scenario: Open another conversation

- **WHEN** the user opens another conversation while auto-scroll is paused
- **THEN** the opened conversation starts with auto-scroll enabled and follows its loading transcript

#### Scenario: Composer controls show the auto-scroll status first
- **WHEN** the chat composer is visible with Session default or an explicitly selected backend
- **THEN** the auto-scroll dot appears first in the controls row below the input, before the backend selector
- **AND** the dot stays in that position whether auto-scroll is enabled or paused

### Requirement: Mark the boundary after completed transcript content

When auto-scroll pauses, chat SHALL place one thin horizontal divider labelled `New messages` after the latest complete transcript item at that moment, before any unfinished assistant draft. Calls and results presented as separate tool rows SHALL count as complete transcript items when displayed. The divider SHALL stay at its original logical boundary as the transcript grows, including through turn completion and message reconciliation.

#### Scenario: Pause while reasoning grows after tool activity

- **GIVEN** a tool call is displayed immediately before an assistant reasoning draft
- **WHEN** the user scrolls up while that draft is growing
- **THEN** the divider appears between the call and the reasoning
- **AND** subsequent reasoning and reply text stay on the same side of the divider, with their Markdown structure intact

#### Scenario: Pause between replies

- **GIVEN** all currently rendered transcript items are complete
- **WHEN** the user scrolls up before any new item appears
- **THEN** the divider appears immediately after the last complete item
- **AND** later transcript items appear below that boundary

#### Scenario: Reconcile live transcript entries

- **GIVEN** auto-scroll is paused and a divider separates completed activity from a streaming reply
- **WHEN** equivalent stored history replaces the live entries after the turn
- **THEN** the reading position and divider boundary are preserved
- **AND** there is exactly one divider until the user returns to the bottom

### Requirement: Return to the latest chat content in two stages

While auto-scroll is paused, chat SHALL show a keyboard-operable down-arrow button at the lower left of the chat content viewport. Its first activation SHALL bring the divider into view and show as much content after it as fits while keeping it visible. If content remains below the viewport, auto-scroll SHALL remain paused and the button SHALL remain available. The next activation SHALL scroll to the bottom, resume auto-scroll and remove the button and divider.

#### Scenario: More content follows the divider than fits in the viewport

- **WHEN** the user activates the down arrow for the first time since pause
- **THEN** the divider is visible and the arrow remains available while content remains below
- **AND** additional updates keep the viewport paused until the user activates the arrow again or manually reaches the bottom

#### Scenario: Reach the end on the first activation

- **WHEN** the user activates the down arrow and the remaining content fits in the viewport with the divider
- **THEN** chat reaches the bottom and resumes auto-scroll
- **AND** the arrow and divider disappear without a second activation

### Requirement: System Memory selects stored memory or documentation

When `built-in-documentation` is advertised, System Memory SHALL offer a source selector with `Stored memory` and `Documentation`, defaulting to stored. The documentation source SHALL offer an audience filter of `user`, `developer`, or `all`. Changing the source or audience SHALL reset pagination and apply to list and search. Without the capability, the existing viewer SHALL remain unchanged.

#### Scenario: The default source is stored memory

- **WHEN** the user opens Memory on a server advertising `built-in-documentation`
- **THEN** the source selector shows `Stored memory`
- **AND** the list and search use stored entries only

#### Scenario: The user browses documentation

- **WHEN** the user selects `Documentation`
- **THEN** the list shows built-in chunks from the selected audience
- **AND** the audience filter offers `user`, `developer`, and `all`

#### Scenario: The user searches documentation

- **WHEN** the user submits a nonblank search with the documentation source selected
- **THEN** the results are bounded documentation matches for the selected audience

#### Scenario: The capability is unavailable

- **WHEN** the server does not advertise `built-in-documentation`
- **THEN** the source selector and audience filter are absent
- **AND** the existing stored-memory viewer is unchanged

### Requirement: Documentation entries are read-only in the viewer

Documentation rows SHALL show origin, audiences, document, and heading alongside their timestamps. The detail view SHALL show the full chunk text and metadata and SHALL NOT offer deletion or editing. Documentation chunk counts SHALL be shown separately from stored statistics.

#### Scenario: A documentation row is opened

- **WHEN** the user opens a documentation entry
- **THEN** the viewer shows its full text, audiences, document, heading, and timestamps
- **AND** it offers no delete or edit action

#### Scenario: Stored statistics remain separate

- **WHEN** documentation is available
- **THEN** the viewer shows documentation counts by audience separately from stored entry, deletion, scope, and project counts

### Requirement: Stored-memory controls remain scoped to stored memory

The Include deleted switch and exact-scope filters SHALL apply only to stored memory. The documentation source SHALL ignore them. Switching back to stored memory SHALL restore the stored filters and start again from the first page.

#### Scenario: Stored filters do not affect documentation

- **WHEN** the user selects documentation while an exact-scope filter or Include deleted is active
- **THEN** the documentation list is not restricted by those stored controls
- **AND** the controls indicate that they apply to stored memory

#### Scenario: Returning to stored memory restores its filters

- **WHEN** the user switches from documentation back to stored memory
- **THEN** the stored filter selections are restored
- **AND** the list starts again from the first page

### Requirement: Persistent inline backend errors
On servers advertising `session-backend-errors`, chat SHALL load all failure pages on session open and refresh them after terminal reconciliation. Each failure SHALL remain visible as a distinct error with reason and safe detail outside collapsed activity, after its anchored message and before later messages. Chat MUST reconcile live and recovered failures by turn ID.

#### Scenario: Restart after a retry
- **WHEN** two turns fail with identical details, a retry succeeds and both server and browser restart
- **THEN** each failed turn has one inline error in its original position and the successful reply remains visible

#### Scenario: Stream and history overlap
- **WHEN** the same failure arrives through a live event, a turn lookup and a history refresh
- **THEN** the error is visible immediately and appears only once after reconciliation

#### Scenario: Missing anchor
- **WHEN** a historical failure has no known position after messages finish loading
- **THEN** chat shows it once with its timestamp and marks its position unknown

#### Scenario: History request fails
- **WHEN** the failure list cannot load
- **THEN** messages and the current live failure remain visible with a retry option for the failed read

#### Scenario: Older server
- **WHEN** the capability is absent
- **THEN** chat retains live failure display and makes no backend error history request

### Requirement: Settings show direct relationships as read-only lists
Each nonempty incoming relationship on a saved resource SHALL have a descriptive heading with the complete count and an expanded list of all visible related names or session titles, once per object. Empty groups SHALL be omitted. The lists SHALL contain no links, disclosure controls or editing actions. Archived or explicitly unavailable entries SHALL have a leading gray dot with an accessible status label. Active entries SHALL have no dot.

#### Scenario: Results span pages
- **WHEN** seven agents reference a backend across two pages and one is archived
- **THEN** the heading counts seven and all seven names appear without interaction
- **AND** only the archived agent has a gray dot labelled as archived

#### Scenario: No related objects
- **WHEN** the selected object has no references of a given kind
- **THEN** that group has no heading or placeholder

### Requirement: Agent selections appear on the selected resources
Agent, backend and integration settings SHALL list agents that currently select the resource as an executor, backend or integration respectively. The lists SHALL reflect saved selections regardless of actual use. The existing affected-chat summary SHALL retain its current behavior.

#### Scenario: Configured delegation
- **WHEN** A selects B as an executor, B explicitly selects itself and C previously delegated to B but removed the selection
- **THEN** B lists A and B as parents and omits C

#### Scenario: Backend and integration selections
- **WHEN** A and B select the same backend and only B selects an integration awaiting credentials
- **THEN** the backend lists both agents
- **AND** the integration lists only B

### Requirement: Managed Skill settings distinguish direct attachments
Managed Skill settings SHALL show separate groups for agents directly attaching the Skill and integrations referencing it. An agent receiving a Skill solely through an integration SHALL be excluded from the agent group.

#### Scenario: Shared Skill
- **WHEN** A attaches a Skill directly, integration I references it and B only selects I
- **THEN** the Skill lists A under agents and I under integrations
- **AND** B is absent

### Requirement: Project settings show direct membership
Project settings SHALL list all sessions currently assigned to that project and all catalog Skills scoped to that project in separate groups. Session activity and shared workspace membership SHALL NOT determine inclusion.

#### Scenario: Project with older sessions
- **WHEN** a project has an inactive session, a recent session and a project Skill
- **THEN** both titles appear under sessions and the project Skill appears under Skills
- **AND** other projects' members, workspace Skills and agents inferred from sessions are absent

### Requirement: Relationship reads respect availability
The WebUI SHALL request only supported relationships and keep settings usable when a read fails. Failed reads SHALL be distinguishable from empty results. Switching objects SHALL clear unrelated results.

#### Scenario: Partial failure
- **WHEN** a project's session request fails and its Skill catalog loads
- **THEN** the UI indicates the session read failure, displays any matching Skills and allows editing

#### Scenario: Unsupported relationship
- **WHEN** the server lacks delegation support
- **THEN** the agent editor omits the parent group and performs no delegation-specific read

### Requirement: Skills and Projects use secondary navigation
The Skills and Projects pages SHALL keep the main navigation and present an independently scrollable, filterable list beside one detail pane. Each list SHALL remember its own adjustable width and stack above the detail on narrow screens.

#### Scenario: Resize and revisit
- **WHEN** a user drags the separator or adjusts it with arrow keys and revisits the page
- **THEN** the chosen width is restored independently of other settings pages
- **AND** Home or double-click restores automatic sizing

#### Scenario: Filter while editing
- **WHEN** a filter hides the selected item among loaded entries
- **THEN** its detail and draft remain intact and clearing the filter restores all loaded rows
- **AND** a filter with no matches shows a distinct no-results message

#### Scenario: Navigate on a narrow screen
- **WHEN** a keyboard user selects an entry in the stacked list
- **THEN** focus reaches the matching detail with visible focus and all actions remain reachable without horizontal page scrolling

### Requirement: Settings selections are addressable
Skills and Projects SHALL prompt for selection at their base addresses. Each row SHALL link to a distinct address and indicate the current selection visually and to assistive technology. Reload and browser history SHALL restore the addressed item within the available scope.

#### Scenario: Return to a later page
- **WHEN** a user opens a later-page entry, selects another, goes Back and reloads
- **THEN** the original entry and its matching detail are restored even if its page initially needs loading

#### Scenario: Missing item or failed lookup
- **WHEN** a linked item is unavailable in the current workspace or catalog
- **THEN** the page explains the missing selection and keeps navigation usable without selecting a substitute
- **AND** a failed request offers retry instead of reporting a missing item

### Requirement: Skill navigation groups entries by catalog
The Skills list SHALL group entries under Managed Skills, Project Skills and Disk Skills in that order, omitting unsupported catalogs. Each group SHALL retain its own loading, empty, retry and pagination controls. Entries within each group SHALL sort by name in ascending, case-insensitive order with numeric comparison. One name filter SHALL apply across all groups. Only managed entries SHALL open editable settings.

#### Scenario: Select namesakes
- **WHEN** managed, registered project and built-in definitions share a name
- **THEN** each has its own link with Global, project name or Built-in context respectively
- **AND** the managed link opens its editor and direct relationships
- **AND** the other links show read-only details without edit or delete actions, with the built-in entry under Disk Skills

#### Scenario: Browse during partial failure
- **WHEN** loading another page of Disk Skills fails while a managed Skill is selected
- **THEN** retry remains in Disk Skills and loaded entries, other groups and the managed draft remain usable

### Requirement: Skill IDs are unique and stable across catalogs
Every Skill catalog entry SHALL expose a UUID ID that is unique across managed and discovered Skills in the active workspace. Repeated discovery of the same Skill source and scope SHALL return the same ID. A discovered Skill exposed through different project scopes SHALL have a distinct ID per scope. Managed Skills SHALL retain their stored ID.

#### Scenario: Discover the same project Skill again
- **WHEN** the catalog is refreshed without changing a discovered Skill's source or project scope
- **THEN** the Skill retains its ID

#### Scenario: Same source is visible through different project scopes
- **WHEN** a Skill source is catalogued for two distinct project scopes
- **THEN** each catalog entry has a distinct ID while retaining its own `skill_ref`

### Requirement: Project navigation follows the active workspace
Projects SHALL present one list of active-workspace project names, with each name shown once per row. Directories SHALL remain editable in the detail form and searchable through the list filter without being repeated in each row. Selecting a project SHALL show its form, supported feature controls and direct membership together in the detail pane.

#### Scenario: Switch projects
- **WHEN** a user switches between two projects
- **THEN** the form, sessions and scoped Skills all belong to the newly selected project
- **AND** changing workspace clears any detail outside the new workspace

#### Scenario: Browse project names
- **WHEN** the project list is displayed
- **THEN** each row shows the project name once without a separate directory label or row-level Edit or Delete buttons
- **AND** selecting a row opens its settings and deletion action in the detail pane

### Requirement: Settings actions preserve list context
Skills and Projects SHALL keep the list available during creation and editing. Creation SHALL open a blank detail form. Successful saves SHALL select the saved record and confirmed deletion of the selected record SHALL return to the base page with focus on a surviving control.

#### Scenario: Create from an empty list
- **WHEN** a user creates the first project or managed Skill
- **THEN** the refreshed list marks the created entry and its settings appear alongside it

#### Scenario: Mutation fails
- **WHEN** saving fails or deletion is refused
- **THEN** the detail retains the draft or selected record and shows the failure without removing the row

### Requirement: Move a session from its sidebar menu

On connections advertising `session-project-move` and `projects`, the sidebar session menu SHALL offer Move to before Delete and after Rename when present. Its keyboard and touch accessible submenu SHALL list all active-workspace projects in sidebar order followed by No project. The current destination SHALL be marked and inert. There SHALL be no create action or drag and drop.

#### Scenario: Choose a destination

- **WHEN** a user opens Move to for a session without a project
- **THEN** No project is marked and projects without sessions are available, including those beyond the first page
- **AND** choosing a project submits only its ID as project_id for that session

#### Scenario: Remove membership

- **WHEN** the user selects No project on a project session
- **THEN** the UI submits an explicit null project_id

#### Scenario: Changed membership

- **WHEN** the server confirms a move
- **THEN** the sidebar reflects the returned membership once and the active conversation stays open
- **AND** for a moved active session the destination expands, the project indicator updates and project-specific panels and subscriptions follow the new membership

#### Scenario: Failed request

- **WHEN** a move fails
- **THEN** the UI reports the error without applying the requested membership, refreshes stale choices and permits retry

#### Scenario: Older connection

- **WHEN** move support is absent
- **THEN** Move to is absent, existing menu actions remain available and no membership patch is sent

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

### Requirement: Operators manage roles alongside agents
On supporting servers the WebUI SHALL provide Roles beside Agents with creation, inspection, editing, duplication, reference browsing, archive and restore. Archived roles SHALL be hidden by default, available via Show archived, read-only and excluded from assignment. Servers without role support SHALL retain the existing agent forms.

The Roles page SHALL follow the shared catalog list-and-detail pattern. The list pane SHALL contain a role filter and role entries styled like other catalog entries. Create role SHALL open a name form in the detail pane. The role name SHALL NOT replace the list filter. Successful creation SHALL select the new role so another role can be created from the page action. Duplicate and Archive/Restore actions SHALL appear at the bottom of the selected role's detail editor, not beside list entries or the name field.

#### Scenario: Understand blocked archival
- **WHEN** a role is still assigned
- **THEN** the UI explains the block and lists linked agents including archived records

### Requirement: Editors show each inheritance layer
The agent editor SHALL offer no role or one active role and aligned columns for defaults, role name and current value. The role editor SHALL show defaults and current value. Parent columns SHALL be read-only and show resolved values. Only the current column SHALL be editable. Defaults SHALL come from the server. Editors SHALL distinguish configured access from actual runtime guarantees.

Boolean values in every inheritance column SHALL use the shared switch presentation. Parent-layer switches SHALL be disabled; only the final editable layer SHALL accept changes. Column headings SHALL identify system defaults, the selected role and agent values explicitly. The UI SHALL NOT render boolean values as the literal strings `true` and `false`.

#### Scenario: Choose and clear a role
- **WHEN** the operator chooses Developer
- **THEN** the middle header reads Developer and every inherited role setting shows its resolved value
- **WHEN** the operator clears the role
- **THEN** the Role column stays visible with blank cells and unpinned current settings follow defaults

#### Scenario: Read each boolean inheritance layer
- **WHEN** an operator inspects a Boolean setting in the role editor
- **THEN** the system-default value is shown as a disabled switch and the role value as an editable switch
- **WHEN** an operator inspects that setting in the agent editor
- **THEN** system-default and role values are shown as disabled switches and only the agent value is editable
- **AND** no layer is presented as a literal `true` or `false`

#### Scenario: Create multiple roles from the catalog page
- **WHEN** an operator chooses Create role
- **THEN** a name form opens in the detail pane while the role filter remains in the list pane
- **WHEN** the operator saves the new role
- **THEN** the new role is selected and the page action remains available to create another role

#### Scenario: Keep role actions with role details
- **WHEN** an operator selects a role
- **THEN** Duplicate and Archive/Restore appear at the bottom of the detail editor
- **AND** role list entries remain styled like the other catalog lists and contain no actions

#### Scenario: Navigate roles as catalog links
- **WHEN** an operator opens Roles
- **THEN** the role links follow the filter directly and use the shared catalog row, including the same selected state as Projects
- **AND** Show archived follows the list
- **WHEN** the operator follows a role link
- **THEN** the URL identifies the selected role and browser Back restores the previous selection

#### Scenario: Use the shared catalog form
- **WHEN** an operator creates or edits a role
- **THEN** the name field and its actions use the same form layout and button styles as Projects

### Requirement: Explicit choices stay visible
Boolean settings SHALL use horizontal switches. Each edit SHALL pin the resulting value. Explicit values including off SHALL have a distinct outline and accessible override indication. A separate accessible reset button SHALL occupy reserved space beside each explicit current value. Scalar settings SHALL support equivalent pin and reset behavior.

#### Scenario: Return to the inherited value by toggling
- **WHEN** a user toggles twice and saves
- **THEN** the pin and reset remain after reopening, with all switches vertically aligned
- **WHEN** the user resets the item
- **THEN** the pin disappears and the value follows its parent without shifting controls

### Requirement: Operators can apply group actions
Both editors SHALL offer enable all, disable all and reset all for boolean groups and a form-wide reset of overrides. Bulk choices SHALL cover the current group across pages, preserve unrelated settings and leave future items inheriting.

#### Scenario: Clear compared with reset
- **WHEN** an operator disables all integrations and saves
- **THEN** every current integration is pinned off
- **WHEN** the operator resets the integration group
- **THEN** all its items inherit again without affecting Skills or role assignment

### Requirement: Choose additional roles in New chat
With `session-roles`, New chat SHALL show **Agent role in this chat** with the selected agent's current role read-only or an explicit empty state. Users SHALL be able to select multiple other active roles from the complete paginated registry. Changing agents SHALL refresh both lists and retain only still-eligible selections. New chats SHALL start without selected extras.

#### Scenario: Switch agents
- **WHEN** the user selects B and C for an agent with A and switches to an agent with B
- **THEN** B is read-only, A is selectable and only C remains selected
- **AND** submission sends only C in `session_role_ids` alongside the usual agent and optional project

#### Scenario: Start with a remembered agent
- **WHEN** New chat preselects the last agent and a selectable role appears on a later page
- **THEN** the agent's current role is read-only, the later role is reachable and no earlier chat selection carries over

#### Scenario: Stale selection
- **WHEN** creation fails with `role_not_found` or `role_archived`
- **THEN** the form explains the failure, refreshes roles, removes invalid selections and waits for the user to resubmit

#### Scenario: Older server
- **WHEN** the server lacks `session-roles`
- **THEN** New chat omits the section, role queries and new request field

### Requirement: Directory views share alphabetical display order
The WebUI SHALL sort loaded entries in directories, pickers and reference lists for Skills, native and MCP integrations, agents, roles, projects, backends and models by ascending display name within each existing group. It SHALL use locale-aware, case-insensitive numeric comparison, fall back to the displayed identifier when unnamed, and break ties by stable identity. Group order and membership SHALL remain unchanged.

#### Scenario: A catalog and a picker show the same names
- **WHEN** a group receives Tool 10, apple and Tool 2 in that order
- **THEN** the English UI shows apple, Tool 2 and Tool 10 in both views

#### Scenario: Duplicate names and updates
- **WHEN** two Skills have equal names in different scopes and another entry is added or renamed
- **THEN** both namesakes remain distinguishable in stable order and the changed entry appears in its new position within its group

### Requirement: Directory ordering preserves choices
Display ordering SHALL preserve existing defaults, selected identities, retained selection sequence, bulk selection semantics and attachment precedence. It SHALL apply only to directory entries.

#### Scenario: Display order differs from saved order
- **WHEN** a user opens an Agent with integrations and Skills attached in reverse alphabetical order and edits only its name
- **THEN** the options appear alphabetically and neither attachment list is rewritten

#### Scenario: A default comes from the original list
- **WHEN** the default backend sorts after another available backend
- **THEN** the original default remains selected

### Requirement: Create a group
With multi-agent-chats, New chat SHALL support one to four ordered agent selections with independent session roles and distinct names. Single-agent chats SHALL retain their existing presentation and behavior. Servers without the capability SHALL receive existing requests only.

#### Scenario: Repeat an agent
- **WHEN** a user adds an eligible agent twice
- **THEN** they can distinguish the names, choose different roles and submit both in displayed order
- **AND** blank or duplicate names prevent group submission

### Requirement: Choose recipients
The group composer SHALL allow one, several or all agents, initially selecting all and restoring the last accepted selection on reopen. It MUST prevent empty sends and competing submissions while busy.

#### Scenario: Address one participant
- **WHEN** the user sends to Reviewer alone and reopens the chat
- **THEN** Reviewer alone is selected and the user can select everyone for the next message

### Requirement: Follow named answers
The group transcript SHALL identify every live and persisted answer and failure by participant display name. The UI SHALL distinguish the current participant, approval requester and ordered waiting participants, restoring progress from HTTP after reconnect. It SHALL offer separate controls to stop the current turn or all work for the message.

#### Scenario: Reopen during approval
- **WHEN** Reviewer has answered, Author awaits approval and Editor is queued
- **THEN** reopening shows Reviewer's named answer, Author's approval request and Editor waiting
- **AND** stopping only Author advances to Editor without another send

### Requirement: Preserve the group draft and controls
While any group answer is pending, the WebUI SHALL disable sending by button and keyboard, preserve typed text and keep stop controls and applicable approval actions available. A raced `409 answers_pending` SHALL preserve the draft. Single-agent sending behavior MUST remain unchanged.

#### Scenario: Draft during approval
- **WHEN** a user types a follow-up while the only selected agent in a group awaits approval
- **THEN** the draft remains editable, sending is disabled and the user can answer the approval or stop work
- **AND** sending becomes available with the draft intact when the queue closes

#### Scenario: Recover after restart
- **WHEN** the client reconnects after the server closes interrupted group turns
- **THEN** stale waits and busy indicators clear and the user can send again

### Requirement: Display group cancellations
The UI SHALL distinguish retained partial answers marked cancelled from participants cancelled before starting, including after reload.

#### Scenario: Stop all during streaming
- **WHEN** the user stops all after seeing part of A's answer with B queued and reloads
- **THEN** A's visible text appears once with a cancelled marker and B is shown as cancelled without an answer

### Requirement: Directory loading respects server capabilities
The WebUI SHALL request `sort=name` for supported paginated directory views when the server advertises `catalog-name-sort`. It SHALL preserve existing pagination controls and apply display ordering across all loaded entries after merging pages or sources.

#### Scenario: Older server
- **WHEN** the capability is absent and a later page contains an earlier name
- **THEN** the UI omits the sort parameter and inserts the new entry in alphabetical position

#### Scenario: Supported server
- **WHEN** a user requests the next page of a name-ordered directory
- **THEN** the request retains the name sort and applicable filters and uses the cursor from that query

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

### Requirement: Stable chat composer layout
The WebUI SHALL align composer actions with the top of the message field and separate the field border from the first action by 0.75rem horizontally. At a fixed available width, a single-agent turn SHALL preserve field width and spacing and replace primary Send with an equally sized Stop in the same position relative to the field.

#### Scenario: Expand the draft
- **WHEN** the user adds lines, pastes multiline text or resizes the field vertically
- **THEN** the top edges of primary Send and any branch button align with the field's top border
- **AND** both retain their one-line button dimensions and the field focus outline remains clear of the buttons

#### Scenario: Wait with branching available
- **WHEN** a single-agent composer switches from two send actions to an active turn
- **THEN** only Stop appears in the action row, matching the primary Send button's width, height and offsets from the field
- **AND** the field width and horizontal gap are unchanged and the former branch position is empty and cannot receive focus
- **AND** when the turn ends both send actions return without shifting the field horizontally

#### Scenario: Wait without branching
- **WHEN** a single-agent composer with only Send switches to Stop
- **THEN** the field keeps its width and gap and Stop occupies the sole Send position without reserving a branch slot

### Requirement: Composer action icons and titles
The WebUI SHALL render Send, Send in new branch, Stop and Stop all as icon buttons, each with a matching accessible name and a text title. Stop SHALL use a filled square and Stop all SHALL use two offset squares.

#### Scenario: Stop a group turn
- **WHEN** a group turn offers Stop and Stop all
- **THEN** both actions appear as equal square icon buttons with distinct icons and the titles “Stop” and “Stop all”

### Requirement: Browse all project sessions

Sessions SHALL list the project's current sessions newest-updated first with cursor pagination, independently of sidebar loading, filtering and age limits. Rows SHALL link to the conversation and show its title, activity indicator, agent membership names, message count, last activity and existing session menu. The page SHALL offer New chat with this project selected when supported.

#### Scenario: Group conversation

- **WHEN** a session contains multiple agent memberships
- **THEN** the Agents column shows a comma-separated list of agent names in alphabetical order without the human participant
- **AND** each name links to the agent page when an agent ID is available
- **AND** narrow screens retain the names in a wrapping layout

#### Scenario: Browse older conversations

- **WHEN** the user selects Load more with an active sidebar search
- **THEN** the next project page appears without duplicates or unrelated sessions
- **AND** moving a row out of the project removes it from this list after confirmation by the server

#### Scenario: Empty or failed read

- **WHEN** the project has no sessions or listing fails
- **THEN** the UI distinguishes an empty list from a retryable failure and preserves previously loaded rows on a failed next page

### Requirement: Consistent icon actions

Board type and action icons SHALL use locally served Material Symbols Outlined. Icon-only controls SHALL provide accessible names, native title hints, visible focus and keyboard and touch operation. The existing Skills and system configuration edit pencils SHALL use the same edit symbol as the board.

#### Scenario: Recognize actions

- **WHEN** a user inspects the board controls
- **THEN** a play triangle starts launch setup, a document links to a conversation, a pencil changes type and overlapping sheets copy the link
- **AND** Take and Finish have distinct, labelled icons and no external font request is needed
- **AND** the add card, card menu, description toggle and available session links have visible icons before pointer hover

#### Scenario: Scan the board in the conversation panel

- **WHEN** the user opens the board or a card in the conversation panel
- **THEN** column and card headings have compact spacing, with the rename icon vertically centered on the column heading
- **AND** New card, Rename, Take, Finish, Copy link and Run use icons with accessible names and title hints

### Requirement: Inline board edit review

Chat SHALL render a dedicated inline approval form for each pending board edit. It SHALL identify the requesting participant, project and card, show the short reason and render the server-provided unified diff for changed fields only. Apply changes SHALL be the filled primary action on the left. Reject SHALL be the neutral final action on the right. Keyboard and stacked layouts SHALL preserve this order.

#### Scenario: Inspect and decide

- **WHEN** a user reviews a multiline proposal
- **THEN** labelled fields show literal context, additions and removals using prefixes and distinct styling independent of color
- **AND** the user can inspect all changes before explicitly applying this preview or rejecting it, without a reusable option or preselected acceptance

#### Scenario: Prevent accidental approval

- **WHEN** a user types agreement in the composer, submits an informational question or presses Enter outside the focused approval action
- **THEN** no edit acceptance is sent
- **AND** unknown or incomplete previews never fall back to an enabled generic approval button

#### Scenario: Record the outcome

- **WHEN** a review resolves or is invalidated by another writer
- **THEN** its controls cease accepting input and its comparison and labelled outcome remain visible in transcript order after reload
- **AND** stale proposals explain that the card changed and require a new proposal

#### Scenario: Multiple participants and recovery

- **WHEN** a group conversation has several pending requests or an answer response is lost
- **THEN** each action targets only its bound request, controls prevent duplicate submission, and reconciliation restores pending and completed reviews without losing the draft or duplicating entries

### Requirement: Navigate linked tasks from chat

With task-session-links the header SHALL show up to three linked task type icons and a +N menu for remaining tasks, omitting the group for zero. Hints and accessible labels SHALL identify each task's title, current status and link origins. The menu SHALL list all linked tasks. Projectless chats SHALL retain task navigation.

#### Scenario: Open in context

- **WHEN** a user selects a task belonging to the current project with an eligible board panel
- **THEN** the panel opens on that card while the draft and current conversation remain intact

#### Scenario: Historical or external task

- **WHEN** the target belongs to a different project, the session has no project or the panel is unsupported
- **THEN** the link opens the owning project's full board focused on the card
- **AND** Back restores the same chat and reload preserves the destination

#### Scenario: Many tasks

- **WHEN** a session has five distinct linked tasks
- **THEN** the header shows three task icons and +2, and the keyboard-accessible menu provides access to all five with origin and status information

### Requirement: Tasks in project Sessions

On supporting servers the project Sessions table SHALL include a Tasks column with direct links to the corresponding full project boards. A single link SHALL show the task type icon with the type name as the icon title before the task title. Multiple links SHALL use the header's compact icon and overflow pattern. No links SHALL leave an empty cell.

#### Scenario: Cross-project row

- **WHEN** a listed chat in B has links to tasks in A and B
- **THEN** selecting each task focuses its correct board and selecting the conversation still opens the chat
- **AND** overlays and links work by keyboard and touch without triggering the row action

### Requirement: Worker indicators on both boards

With task-result-history, project and compact board cards SHALL expose active workers independently of the historical taker and linked chats. The primary identity SHALL be the executing roster or individual. Show the initiator separately when distinct. Multiple workers SHALL show a numeric indicator derived from list length. An In progress card with zero workers SHALL display an accessible warning with the hint No active workers. Other columns SHALL omit that warning.

#### Scenario: Inspect parallel work

- **WHEN** a manual worker and a group launch are active
- **THEN** the card shows two active executions and expandable details identify each actor or roster, start time and available session link
- **AND** the group is counted once regardless of its membership count

#### Scenario: Resume stalled work

- **WHEN** a card has no active workers in In progress, even with older successful results
- **THEN** it shows the warning, offers eligible starts and has no actionable Finish
- **AND** starting work clears the warning without clearing history

#### Scenario: Human starts work for an agent

- **WHEN** a user launches a task with Beam as the only agent
- **THEN** both board views identify Beam as the current executor without requiring expansion
- **AND** details distinguish Run and the human initiator from any historical taker without depicting a second active worker

#### Scenario: Manual work and historical taker

- **WHEN** an active manual worker has no roster
- **THEN** the actor identifies the worker and the historical taker is never substituted for a missing current executor
- **AND** an old taker and a newer Run can be distinguished with keyboard and screen reader access

#### Scenario: Choose an execution to finish

- **WHEN** a user opens Finish with overlapping assignments including repeated work by the same displayed agent
- **THEN** targets show the same executor names and origins as the card with start time and sufficient distinguishing details
- **AND** the dialog still requires explicit selection among multiple eligible workers and never offers scenario-controlled workers

### Requirement: Complete work in a shared dialog

Both boards SHALL use the same accessible Finish modal. It SHALL show the task, target worker and required multiline Result field. With multiple eligible targets the user SHALL explicitly choose one. The primary Finish action SHALL precede neutral Cancel, on the left in a horizontal layout. Confirmation SHALL stay disabled until a valid target and nonblank text are present.

#### Scenario: Submit or dismiss

- **WHEN** the user confirms a valid summary
- **THEN** duplicate submission is suppressed and the returned history and column are reflected on both boards
- **AND** dismissing before submission writes nothing and returns focus to the opener

#### Scenario: Concurrent finish

- **WHEN** the chosen worker finishes elsewhere while the form is open
- **THEN** the UI preserves the entered text, refreshes the card and explains the conflict without automatically selecting or finishing another worker

### Requirement: Expandable card results

Both boards SHALL offer an expandable Results section with total count and newest-first history. Entries SHALL show outcome, timestamp, available author, readable summary and links to accessible documents and conversations. The section SHALL support keyboard operation, pagination, loading, empty and retry states. Existing linked sessions and run history SHALL remain usable.

#### Scenario: Read mixed history

- **WHEN** a user expands Results after repeated work
- **THEN** completed, failed and cancelled entries are distinguishable without relying on color, and legacy documents open without fabricated summaries
- **AND** the user can inspect prior results before starting more work

#### Scenario: Older server

- **WHEN** task-result-history is absent
- **THEN** no worker, history or stall UI is inferred from old taker metadata, and the existing direct Finish action is preserved
