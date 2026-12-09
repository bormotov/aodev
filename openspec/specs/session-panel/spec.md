# session-panel Specification

## Purpose

Give each session a second pane beside the conversation for project-scoped tools, keep the pane's open state and tab on the session, and keep its data current through durable session events.

## Requirements

### Requirement: Session panel state is stored on the session

Each session SHALL store whether its panel is open and which tab it shows. New and upgraded sessions SHALL start closed with no tab, and closing the panel SHALL keep the selected tab. The state SHALL be readable with the session and changeable through the session merge patch. A tab identifier SHALL be an opaque string that the server stores without interpreting it.

#### Scenario: Default state

- **WHEN** a session is created, or an existing session is read after an upgrade
- **THEN** its panel is closed and no tab is selected

#### Scenario: Open on a tab and close again

- **WHEN** a client opens the panel on a tab and later closes it
- **THEN** the session reports the panel open on that tab, and later closed with the same tab retained

#### Scenario: Unknown tab identifier

- **WHEN** a client stores a tab identifier the server does not know
- **THEN** the server accepts it and returns it unchanged

### Requirement: Panel tabs declare what they require

A panel tab SHALL declare the session context and server capabilities it requires. A tab whose requirements are unmet SHALL be unavailable. A stored open panel whose tab is unavailable SHALL be treated as closed. When no tab is available the session page SHALL offer no control that opens the panel.

#### Scenario: Session without a project

- **WHEN** a session has no project
- **THEN** tabs that require a project are unavailable and the session page offers no panel control

#### Scenario: Server without the tab's capability

- **WHEN** the server does not advertise a capability that a tab requires
- **THEN** that tab is unavailable

#### Scenario: Stored tab becomes unavailable

- **WHEN** a session stores an open panel on a tab that is no longer available
- **THEN** the panel is treated as closed and the stored state is left unchanged

### Requirement: Panel links address a tab and an item

A session link SHALL be able to name the panel, a tab and an item within that tab. Opening such a link SHALL apply the named tab to the session's panel state and select the item. The selected item SHALL be carried by the address and SHALL NOT be stored on the session. A link naming a session that does not exist SHALL show the session-not-found view.

#### Scenario: Open a panel link in a fresh browser

- **WHEN** a copied link naming a session, a tab and an item is opened in a fresh browser view
- **THEN** that session opens with the panel on the named tab and the item selected, showing its current state

#### Scenario: Move between items with browser history

- **WHEN** a user selects one item and then another
- **THEN** Back returns to the previously selected item

#### Scenario: Link to a missing session

- **WHEN** a link names a session that does not exist
- **THEN** the UI shows the session-not-found view

### Requirement: Panel data updates arrive as durable session events

The server SHALL deliver panel data update events through the session event stream to every session of the affected project. These events SHALL be durable, ordered with the other session events, replayable after a reconnect with a retained `Last-Event-ID`, and subject to the same retention and expiry rules. An event SHALL carry no panel data beyond the identifiers needed to refresh.

#### Scenario: A change in another session

- **WHEN** panel data changes for a project while two of its sessions hold open streams
- **THEN** each stream delivers one update event, in event order

#### Scenario: Reconnect after a missed change

- **WHEN** a client reconnects with a retained `Last-Event-ID` after a change
- **THEN** it receives the update events after that ID

#### Scenario: Unrelated sessions

- **WHEN** panel data changes for one project
- **THEN** sessions of other projects and sessions without a project receive no event

### Requirement: Panel layout and dismissal

The panel SHALL appear as a second pane beside the conversation on the session page. Its width SHALL be resizable by pointer and keyboard and remembered on the device. At narrow widths the panel SHALL open as an overlay drawer that closes on Escape or overlay activation and restores focus to its opener. Closing the panel through a dismissal SHALL NOT add a browser history entry.

#### Scenario: Resize the panel

- **WHEN** a user drags the separator or adjusts it with the keyboard
- **THEN** the width changes within its bounds and the choice is remembered across visits

#### Scenario: Dismiss the drawer at a narrow width

- **WHEN** the panel is open at a narrow width and the user presses Escape
- **THEN** the panel closes, focus returns to its opener, and the address gains no history entry
