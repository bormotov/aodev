# agent-tool-surface Specification

## Purpose

Keeps the built-in agent tool surface predictable as it grows: one catalog of the parts an
agent can inspect, one argument vocabulary and naming grammar, and errors that teach the
next call.

## Requirements

### Requirement: One part catalog defines the built-in surface

The built-in introspection tools SHALL derive their kind values, dispatch, description
topics, guide tables and error text from one part catalog. Each part SHALL declare a
canonical identifier, aliases, a summary, and the operations (describe, list, get) it
supports. No tool SHALL keep a second hardcoded kind list.

#### Scenario: A part gains an operation

- **WHEN** a catalog entry adds list support
- **THEN** the list tool accepts and dispatches that kind without editing a separate enum
- **AND** the tool description and guide table show the new operation

#### Scenario: A tool kind drifts from the catalog

- **WHEN** automated coverage compares the catalog with the advertised tool schemas
- **THEN** it fails naming the kind and the operation that drifted

### Requirement: Kind names are canonical and aliased

Kind values SHALL be lowercase singular identifiers. Documented plural and legacy aliases
SHALL resolve to the same part, results SHALL echo the canonical identifier, and cursors
SHALL bind to it so an alias cannot fork pagination.

#### Scenario: A plural alias is used

- **WHEN** a caller passes kind `agents` to describe, list or get
- **THEN** the result is the same as for kind `agent` and reports `agent`
- **AND** a cursor obtained through one spelling continues the other

### Requirement: Operation availability is explicit per kind

Each part SHALL declare which of describe, list and get it supports. A tool schema SHALL
offer only the kinds it supports. A known kind sent to an unsupported operation SHALL fail
with an error that names the operation supporting it and lists the values the called tool
does accept.

#### Scenario: A get-only kind is listed

- **WHEN** an agent calls `system_list` with kind `defaults`
- **THEN** the error says defaults is not listable and points to `system_get` with id `current`
- **AND** it lists the kinds `system_list` supports

#### Scenario: An unknown kind is used

- **WHEN** an agent calls an introspection tool with a kind absent from the catalog
- **THEN** the error lists valid values for that tool and suggests the nearest known kind when one exists

### Requirement: Shared arguments keep one name and order

Tools SHALL use the same argument name for the same concept and SHALL order properties as
required discriminators, filters, then pagination. Documented family exceptions, such as
`entry_id` in memory entry tools, SHALL be recorded in the style guide.

#### Scenario: Two families take a page size

- **WHEN** a list operation in any family accepts a page size or continuation
- **THEN** the arguments are named `limit` and `cursor` and follow the filters

### Requirement: Include is a validated value array

Extension flags SHALL be passed as an `include` array whose allowed values are defined per
kind and operation. Unknown, unsupported or duplicate values SHALL fail with the allowed
values. Array order SHALL NOT change results or cursor binding.

#### Scenario: Text is requested where it is not offered

- **WHEN** an agent passes `include` `["text"]` to `system_list`
- **THEN** the call fails and says text applies to `system_get` for the relevant kinds

### Requirement: Pagination defaults are uniform

List operations SHALL default `limit` to 20, accept 1 to 50, and return opaque cursors
bound to the canonical kind, filters, include values and caller scope.

#### Scenario: Default page size

- **WHEN** an agent omits `limit` on a list operation
- **THEN** at most 20 items are returned

### Requirement: Tool names follow a documented grammar

Built-in tool names SHALL follow one grammar: family tools as `<family>_<verb>`,
specialized views as `<family>_<resource>`, action tools as `<verb>_<object>`, and
shell-style workspace tools as a documented exception. The style guide SHALL list the
grammar and every current exception.

#### Scenario: A new tool is named

- **WHEN** a built-in tool is added
- **THEN** its name matches one grammar form, and an exception is recorded in the style guide

### Requirement: Renames preserve stored history

When a built-in tool is renamed or merged, stored calls from earlier sessions SHALL remain
recognized as their tool family for prompt replacement, replay and display, without
rewriting stored transcripts.

#### Scenario: A pre-rename transcript is replayed

- **WHEN** a session recorded `system_list_models` before the rename is resumed
- **THEN** its stored result is still treated as system information
- **AND** the transcript stays readable under the legacy name

### Requirement: The style guide is the reference for future additions

The project SHALL keep a developer-facing style guide describing the catalog, vocabulary,
naming grammar, error rules and a checklist for adding or changing a tool. Guide
references and advertised tool schemas SHALL be checked against the catalog automatically.

#### Scenario: A guide cites a renamed tool

- **WHEN** a built-in guide references a tool name that no longer exists
- **THEN** the automated check fails naming the guide and the reference
