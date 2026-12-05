# chat-commands Specification

## Purpose

Defines how a session discovers reusable prompts and invokes harness actions through structured or slash-prefixed input.

## Requirements

### Requirement: Session commands have a structured invocation

The harness SHALL offer command discovery and invocation for an eligible session and caller. Structured invocation takes a case-sensitive name without a leading slash and an argument string. Text submission through the command-aware entry point SHALL dispatch to the same operation. Both forms SHALL use the session's current agent, eligible workspace, and stored project.

#### Scenario: Equivalent invocations

- **WHEN** a caller submits `/search release notes` or invokes `search` with the argument string `release notes` under the same session context
- **THEN** both forms run the same search action with the same query and result shape

#### Scenario: Slash parsing and escaping

- **WHEN** the first character is `/` and a command name immediately follows
- **THEN** the harness uses the first whitespace-delimited token as the name and the remainder after the separating whitespace as arguments
- **WHEN** the input begins with `//`
- **THEN** the harness removes one slash and submits the text as an ordinary user message without parsing it again
- **WHEN** the input is a bare slash, a slash followed immediately by whitespace, or text whose first character is something other than a slash
- **THEN** ordinary message handling applies

#### Scenario: Unknown command

- **WHEN** a caller invokes an unknown or unavailable command name
- **THEN** the harness returns an unknown-command error that identifies the name and points to `help`
- **AND** it starts no model turn and appends no ordinary user message

### Requirement: The catalog exposes the effective commands and their origins

The catalog SHALL return one effective entry per name with its kind, origin and optional description. Templates SHALL resolve by name in project, workspace, global, and built-in order. The system names `compact`, `search`, and `help` SHALL be reserved and report system origin.

#### Scenario: Context limits a command source

- **WHEN** two sessions share an agent but have different projects
- **THEN** each catalog uses its own eligible project directory and neither sees the other's project commands
- **AND** a missing project directory falls back to the eligible workspace, global and built-in layers

#### Scenario: A template shadows another template

- **WHEN** an eligible workspace and project define the same name
- **THEN** the catalog and invocation use the project definition and its origin
- **AND** removing that file exposes the workspace definition on the next resolution

#### Scenario: A template uses a reserved name

- **WHEN** a project defines a template named `help`
- **THEN** the catalog lists the harness action for `help` and invoking it runs that action

### Requirement: Command templates are trusted OpenCode-style Markdown files

The harness SHALL discover UTF-8 Markdown command files from eligible command directories and apply the same directory trust policy and containment rules used by disk Skills. The relative path without the Markdown extension supplies the name, the trimmed body supplies the template, and optional YAML frontmatter supplies the description.

#### Scenario: Nested template

- **WHEN** an eligible command directory has `team/review.md` with a description in its frontmatter
- **THEN** the catalog lists `team/review` with that description and origin

#### Scenario: Ineligible file

- **WHEN** trust is disabled, a command file escapes its source root, or a command file is malformed
- **THEN** the file is unavailable for discovery and invocation
- **AND** eligible lower-priority definitions can still supply that name

### Requirement: Templates expand arguments into an ordinary user turn

The harness SHALL expand `$ARGUMENTS` with the argument string and numbered placeholders with quote-aware positional arguments. The highest numbered placeholder SHALL consume the rest of the positional arguments and missing positions SHALL expand to empty text. A template without placeholders SHALL append nonblank arguments after a blank line. Expansion SHALL be single-pass.

#### Scenario: Positional expansion

- **WHEN** the template is `Review $1 for $2.` and the arguments are `src/api.py "error handling" and logging`
- **THEN** the harness submits `Review src/api.py for error handling and logging.` as a user message using the session's existing agent settings

#### Scenario: No secondary evaluation

- **WHEN** a template or its arguments contains shell substitution syntax or argument text includes a slash command or another placeholder
- **THEN** expansion does not execute a shell, dispatch another command, or reinterpret inserted arguments
- **AND** template metadata cannot change the session agent or model

### Requirement: System actions return durable harness results

A system action SHALL run without its own inference request. The harness SHALL persist accepted system-action outcomes as structured session history events, including the command name, origin, outcome, and displayable result or safe failure details. These events SHALL remain outside ordinary messages and model context.

#### Scenario: Help lists the effective catalog

- **WHEN** a caller invokes `help` without arguments
- **THEN** the result lists the effective commands and their origins for the current session
- **AND** the stored event and returned result describe the same catalog

#### Scenario: Search delegates to existing search

- **WHEN** a caller invokes `search` with a nonblank query
- **THEN** the harness queries all available existing search sources the caller is permitted to read
- **AND** the initial memory provider uses existing all-memory query behavior, excludes deleted entries, and returns bounded results with their source
- **AND** an empty result is distinguishable from an unavailable or failed search

#### Scenario: Invalid arguments

- **WHEN** a caller invokes `search` with a blank query or passes nonblank arguments to `help` or `compact`
- **THEN** the harness returns usage guidance before performing the action

### Requirement: Explicit compaction reduces the active session context

On `compact`, the harness SHALL deterministically summarize an older prefix of committed conversation and retain a recent suffix of complete exchanges. It SHALL save the result under the memory compaction rules before publishing the new context. Original messages SHALL remain available in session history.

#### Scenario: Next turn uses the compacted context

- **WHEN** a session with reducible history successfully compacts
- **THEN** subsequent model turns use a compact summary followed by the retained recent exchanges and later messages
- **AND** the command outcome identifies the compaction and memory-save disposition

#### Scenario: No reducible activity

- **WHEN** there is no older context to reduce, including a repeat invocation without newly eligible history
- **THEN** the harness returns a no-op outcome without creating another summary or memory write

#### Scenario: Compaction cannot complete safely

- **WHEN** a turn is active or awaiting user input, or required memory persistence fails
- **THEN** compaction does not publish a new context boundary
- **AND** the caller receives a safe explanation
