# Spec Delta

## MODIFIED Requirements

### Requirement: Connect to a compatible API
The UI SHALL attempt the same-origin API on startup and offer an API base URL and bearer token when connection needs intervention. It SHALL show the implementation, version and capabilities returned by `getInfo`, and distinguish unreachable servers, unauthorized responses and unsupported API versions.

#### Scenario: Connect to a compatible server
- **WHEN** a user connects to a reachable supported API
- **THEN** the UI shows its implementation, version and capabilities and opens the session view

#### Scenario: Public info does not authenticate
- **WHEN** `getInfo` succeeds but a protected operation returns 401
- **THEN** the UI returns to sign-in and requests valid credentials

#### Scenario: Server unreachable
- **WHEN** startup cannot reach the API
- **THEN** the UI offers retry and explains how to start the server

### Requirement: Browser credentials have explicit persistence
The token and base URL SHALL persist in local storage. A 401 from any operation SHALL return the user to sign-in. Sign-out SHALL clear saved credentials. The sign-in view SHALL provide a token field and point to `aodev token`.

#### Scenario: Remember choice changes persistence
- **WHEN** a user signs in successfully
- **THEN** the token persists in local storage for subsequent visits

#### Scenario: Sign out
- **WHEN** the user signs out
- **THEN** saved credentials are removed and sign-in is offered

## ADDED Requirements

### Requirement: Fragment login
The UI SHALL read a `#token=` login fragment, save the token and remove the fragment with history replacement before routing begins.

#### Scenario: Login link and reload
- **WHEN** a valid login link is opened and the page is reloaded
- **THEN** the application opens without a sign-in prompt and the token is absent from the address bar

### Requirement: Useful not-found views
An unknown app route SHALL show a page-not-found view; a `session_not_found` response SHALL show a session-not-found view. Each SHALL link to the session list when signed in and offer sign-in when signed out.

#### Scenario: Missing session
- **WHEN** a signed-in user opens a nonexistent session
- **THEN** the UI explains that it was not found and links to the session list
