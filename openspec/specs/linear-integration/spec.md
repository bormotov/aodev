# linear-integration Specification

## Purpose

Lets selected agents read and update Linear teams, issues, comments and projects through an operator-configured connection.

## Requirements

### Requirement: Operators configure Linear through the integrations catalog

The regular server SHALL expose Linear with ID `linear`, display name Linear and default endpoint `https://api.linear.app`. It SHALL use the catalog's existing write-only personal API key and optional managed Skill behavior.

#### Scenario: Linear is available to configure

- **WHEN** an operator opens the integrations catalog on a regular server before configuring Linear
- **THEN** Linear appears with the default endpoint, no attached Skill and a status indicating that it needs an API key

#### Scenario: An operator configures and selects Linear

- **WHEN** an operator saves a Linear personal API key, optionally saves instructions, selects Linear for an agent and reloads the settings
- **THEN** the catalog and agent editor show the saved instructions and key presence without returning the key
- **AND** the same agent can select other integrations independently

#### Scenario: A selected connection is not ready

- **WHEN** a selected Linear connection has no usable credential or its credential cannot be decrypted
- **THEN** the turn receives no Linear tools or guide
- **AND** the connection status reports that configuration needs attention

### Requirement: Linear reads team and user metadata

`linear_list_teams` SHALL list accessible teams with their IDs, keys, names and bounded workflow states and labels. `linear_list_users` SHALL list accessible users with their IDs, names and display names. Both SHALL accept an optional limit from 1 to 50, default to 20, accept an opaque cursor and return the next cursor when more results exist.

#### Scenario: An agent finds a team and its workflow states

- **WHEN** the agent calls `linear_list_teams` without a cursor
- **THEN** the tool returns up to 20 teams in provider order with their IDs, keys, names, workflow states and labels
- **AND** it returns a next cursor when more teams are available

#### Scenario: An agent finds a user to assign

- **WHEN** the agent calls `linear_list_users` with a limit
- **THEN** the tool returns up to that many users with IDs, names and display names

### Requirement: Linear lists issues with filters and pagination

`linear_list_issues` SHALL list issues ordered by most recently updated. It SHALL accept optional team, project, assignee and workflow-state UUID filters, an optional case-insensitive text query, an archived-inclusion flag, a limit from 1 to 50 and an opaque cursor. It SHALL return bounded identifiers, titles, states, assignees, priorities, teams, projects, labels, timestamps and URLs with the next cursor.

#### Scenario: An agent lists a team's open work

- **WHEN** the agent calls `linear_list_issues` with a team ID and a limit
- **THEN** the tool returns up to that many issues for the team with bounded summaries
- **AND** an empty match returns an empty result array

#### Scenario: An agent searches issue text

- **WHEN** the agent calls `linear_list_issues` with a nonblank query
- **THEN** the tool matches the query against issue titles and descriptions and returns the bounded matches

#### Scenario: The agent requests an invalid filter or limit

- **WHEN** the agent supplies an unknown argument, an invalid limit, a cursor over 512 characters or a malformed UUID filter
- **THEN** the tool returns an argument error without contacting Linear

### Requirement: Linear reads one issue and its comments

`linear_get_issue` SHALL accept an issue UUID or human identifier such as `ENG-123` and return a bounded issue summary. By default it SHALL include up to 10 comments, each with its author, body, creation time and URL, and SHALL accept a comment limit from 1 to 20.

#### Scenario: An agent reads an issue discussion

- **WHEN** the agent calls `linear_get_issue` with a valid identifier and no comment limit
- **THEN** the tool returns the issue with its description, state, team, project, assignee, labels, URL and up to 10 comments

#### Scenario: The issue does not exist

- **WHEN** Linear returns no issue for the supplied value
- **THEN** the tool returns a sanitized not-found failure

### Requirement: Linear lists projects

`linear_list_projects` SHALL list accessible projects with bounded IDs, names, states, progress, target dates and URLs. It SHALL accept an archived-inclusion flag, a limit from 1 to 50, default to 20, accept an opaque cursor and return the next cursor when more results exist.

#### Scenario: An agent finds a project for new work

- **WHEN** the agent calls `linear_list_projects` without a cursor
- **THEN** the tool returns up to 20 projects with bounded summaries and the next cursor when available

### Requirement: Linear creates issues

`linear_create_issue` SHALL require a team ID and a nonblank title of at most 255 characters. It SHALL accept a bounded Markdown description, assignee, workflow state, project, priority from 0 to 4, up to 20 label IDs and a parent issue. It SHALL report a successful mutation with the issue's ID, identifier, title, state, team and URL, and SHALL fail the call when Linear reports an unsuccessful mutation.

#### Scenario: An agent files an issue

- **WHEN** the agent calls `linear_create_issue` with a team ID and title
- **THEN** the server sends one creation mutation and returns the created issue's identifier and URL
- **AND** no issue is created when the arguments fail validation

#### Scenario: An issue creation is rejected

- **WHEN** Linear reports a failed creation mutation
- **THEN** the tool reports a sanitized failure without retrying the mutation

### Requirement: Linear updates issues

`linear_update_issue` SHALL require an issue UUID or identifier and at least one changed field: title, description, assignee, workflow state, project, priority or label IDs. It SHALL report a successful mutation with the issue's ID, identifier, title, state, team and URL, and SHALL fail the call when Linear reports an unsuccessful mutation.

#### Scenario: An agent moves or edits an issue

- **WHEN** the agent calls `linear_update_issue` with an issue identifier and at least one valid change
- **THEN** the server sends one update mutation and returns the updated issue summary

#### Scenario: The update contains no changed field

- **WHEN** the agent calls `linear_update_issue` without any recognized changed field
- **THEN** the tool returns an argument error without contacting Linear

### Requirement: Linear adds comments

`linear_add_comment` SHALL require an issue UUID or identifier and a nonblank Markdown body of at most 20,000 characters. It SHALL accept an optional parent comment ID for a threaded reply and return the created comment's ID, URL and creation time when Linear reports success.

#### Scenario: An agent posts a comment

- **WHEN** the agent calls `linear_add_comment` with a valid issue and body
- **THEN** the server sends one comment mutation and returns the new comment's identity and URL

#### Scenario: The comment mutation fails

- **WHEN** Linear rejects the comment or reports an unsuccessful mutation
- **THEN** the tool reports a sanitized failure and makes no retry

### Requirement: Linear requests are bounded and keep credentials private

Every Linear tool SHALL validate arguments before networking, send one GraphQL request to `<endpoint>/graphql` with the personal API key in the `Authorization` header, use 5-second connect and 15-second I/O timeouts, cap decoded responses at 2 MiB and disable redirects and environment proxies. GraphQL errors and provider failures SHALL produce fixed safe diagnostics. Keys, request headers and raw upstream messages SHALL be absent from results, events and logs.

#### Scenario: The provider rejects the key or limits the request

- **WHEN** Linear responds with an authentication, permission, rate, complexity or usage failure
- **THEN** the tool returns a safe diagnostic through the ordinary tool execution path
- **AND** it does not retry the request

#### Scenario: The response is invalid or oversized

- **WHEN** Linear returns malformed JSON, an invalid GraphQL envelope, a redirect or a body over the size limit
- **THEN** the tool returns a sanitized failure and discards the response

#### Scenario: The provider echoes the key

- **WHEN** returned issue, comment or error text contains the configured key
- **THEN** the tool replaces it with a redaction marker before returning the result

### Requirement: Linear provides an automatic using-linear guide

The server SHALL ship a built-in `using-linear` Skill and offer it on demand to tool-capable turns whenever Linear tools are available, without a saved attachment or operator action. A direct effective Skill with the same name SHALL take precedence. The guide SHALL explain when to use each Linear tool, how to resolve IDs, when to read before writing, how to confirm consequential changes and how to cite issues.

#### Scenario: A Linear-enabled turn can load the guide

- **WHEN** a tool-capable turn receives Linear tools
- **THEN** `using-linear` is available through the on-demand Skill loader
- **AND** the operator does not need to attach or save it

#### Scenario: Linear tools are unavailable

- **WHEN** a turn has no Linear tools, or its backend has no tool support
- **THEN** the turn does not receive the `using-linear` guide

#### Scenario: The operator supplies a same-name Skill

- **WHEN** a direct or managed Skill named `using-linear` is effective in the session
- **THEN** the turn uses that Skill instead of the built-in guide
