# Spec Delta

## MODIFIED Requirements

### Requirement: Atomic recipient selection
Both stores SHALL snapshot ordered participant names and initial active role labels when a group roster is established or upgraded. Both stores SHALL commit the accepted recipient IDs in participant order with the single input and first turn. Both stores SHALL retain each message's effective recipients independently of remaining work and the remembered selection. A mention override MUST leave the remembered selection unchanged. A failed admission MUST NOT change either.

#### Scenario: Race to send
- **WHEN** two submissions with different recipients compete for an idle group
- **THEN** only the winner's input, first turn and selection are stored and only its remaining recipients wait

#### Scenario: Upgrade a single-agent session
- **WHEN** an existing session reopens after upgrade
- **THEN** its original memberships, roles, context and history remain intact with its agent as sole default recipient and no waiting work

#### Scenario: Restart with queued mentions
- **WHEN** A was remembered, a mention targeted B and C and the server restarts while C waits
- **THEN** the input still addresses B and C, C is cancelled and A remains the default
