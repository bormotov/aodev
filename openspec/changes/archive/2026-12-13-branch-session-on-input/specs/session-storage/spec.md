## MODIFIED Requirements

### Requirement: Delete removes a session and its messages
A session and all of its messages can be deleted. A session with descendants SHALL require explicit recursive confirmation for the current subtree. Deletion SHALL respect existing busy and access checks across the subtree, commit atomically and preserve sessions outside it.

#### Scenario: Delete removes the session
- **WHEN** a session is deleted
- **THEN** retrieving it raises SessionNotFound and its messages are gone

#### Scenario: Delete of unknown session raises SessionNotFound
- **WHEN** an unknown session is deleted
- **THEN** the store raises SessionNotFound

#### Scenario: Confirm only a complete eligible subtree
- **WHEN** an authorized user requests deletion of a session with descendants
- **THEN** a nonrecursive attempt preserves all sessions, and the UI requests confirmation before deleting the subtree
- **AND** declining leaves the entire tree intact

#### Scenario: Membership changes before confirmation
- **WHEN** another child is created after the confirmation prompt or a member becomes busy
- **THEN** deletion is refused without partial changes and a refreshed check is required

#### Scenario: Confirm eligible subtree
- **WHEN** the user confirms recursive deletion of an eligible subtree
- **THEN** the root and every descendant and their session-owned data are removed together, while ancestors and siblings remain readable
