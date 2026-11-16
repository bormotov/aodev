# WebUI Delta

## MODIFIED Requirements

### Requirement: Connect to a compatible API
The UI SHALL attempt the same-origin API on startup and offer an API base URL and bearer token when connection needs intervention. It SHALL show the implementation, version and capabilities returned by `getInfo` on System, and distinguish unreachable servers, unauthorized responses and unsupported API versions. After authentication it SHALL resolve the requested route, including the startup landing route.

#### Scenario: Connect to a compatible server
- **WHEN** a user connects to a reachable supported API
- **THEN** the UI opens the requested route or resolves the startup landing route

#### Scenario: Public info does not authenticate
- **WHEN** `getInfo` succeeds but a protected operation returns 401
- **THEN** the UI returns to sign-in and requests valid credentials

#### Scenario: Server unreachable
- **WHEN** startup cannot reach the API
- **THEN** the UI offers retry and explains how to start the server

### Requirement: Useful not-found views
An unknown app route SHALL show a page-not-found view; a `session_not_found` response SHALL show a session-not-found view. When signed in, each SHALL appear inside the shell and link to session navigation; when signed out, each SHALL offer sign-in.

#### Scenario: Missing session
- **WHEN** a signed-in user opens a nonexistent session
- **THEN** the UI explains that it was not found inside the shell and links to session navigation
