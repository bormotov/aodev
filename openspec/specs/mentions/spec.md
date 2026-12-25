# mentions Specification

## Purpose

Let people address group members in shared messages and see when an agent needs a decision.

## Requirements

### Requirement: Recognize whole mentions
In mention mode the system SHALL scan each visible text part independently. A mention starts with @ at the start or after a character other than a name character or @. Match the maximal run of name characters after @ by case folding against the roster, all and user. Unknown tokens SHALL remain text. Preserve original content.

#### Scenario: Exact match
- **WHEN** a user writes "a@Sam.org (@SAM), @Sammy @Mystery" with only Sam and Jo present
- **THEN** only (@SAM) contains a recognized mention

### Requirement: Address agents from ordinary user input
Only ordinary local user sends in mention mode SHALL route by mention. Take the union of named agents across parts, with @all selecting every agent. User-authored @user SHALL neither target an agent nor flag attention.

#### Scenario: Multiple parts
- **WHEN** text parts contain "@Jo @Missing" and "@Sam @Jo"
- **THEN** Jo and Sam are each addressed once

#### Scenario: Everyone
- **WHEN** a user sends "@Jo @ALL"
- **THEN** all agent memberships are addressed once

#### Scenario: Other sources
- **WHEN** system or cross-session input contains @all
- **THEN** its existing delivery rules apply unchanged

### Requirement: Agent attention
An agent's visible @user SHALL mark that message for user attention in mention mode. Agent mentions including @all SHALL be references only and MUST NOT initiate turns. Private reasoning, tool data and hidden content SHALL have no effect.

#### Scenario: Ask for approval in chat
- **WHEN** an agent writes "@Sam suggested Friday. @user does that work?"
- **THEN** the reply calls the user and Sam receives no new turn

#### Scenario: Hidden text
- **WHEN** only a tool result contains @user
- **THEN** no reply is marked
