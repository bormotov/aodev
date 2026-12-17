# Spec Delta

## MODIFIED Requirements

### Requirement: Memory write provenance is harness-owned

The shared memory boundary SHALL derive creation provenance from trusted runtime workspace, project, agent, user and session context and creation time from a trusted clock. The harness SHALL snapshot method, originating turn, backend and model when applicable at creation. Unknown values SHALL remain unknown. Write payloads and free-form metadata SHALL have no authority to set scope, provenance or timestamps.

#### Scenario: Provenance follows the stored session and request identity

- **WHEN** a session write targets a project session and caller metadata contains conflicting IDs
- **THEN** provenance uses the project's owning workspace, stored project, referenced agent, resolved viewer or turn user, stored session ID, and harness creation time
- **AND** metadata is retained as data independently of those fields

#### Scenario: An existing entry predates expanded provenance

- **WHEN** the harness reads an existing entry after upgrade
- **THEN** the entry retains its original scope, text, metadata, IDs, timestamps and any recorded source values
- **AND** previously unrecorded source fields are null on the wire

#### Scenario: Distinguish writers
- **WHEN** an ordinary tool, lifecycle pass, explicit compaction or HTTP request creates a stored entry
- **THEN** its method is respectively `tool`, `automatic`, `compaction` or `api`
- **AND** a session HTTP write does not attribute inference to the configured model

#### Scenario: Preserve generation evidence
- **WHEN** a model creates an entry in a turn
- **THEN** the source includes its turn ID, backend ID and model reported by write time, or the requested model when no reported model is available
- **AND** later agent edits, duplicate adds and memory updates leave the creation source intact

### Requirement: Agent memory descriptions guide durable use

Memory tool descriptions SHALL explain that durable entries may contain decisions and reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls, and the durable status of unfinished work. They SHALL direct agents to exclude facts available in code or docs, transcripts, secrets, and temporary task state.

#### Scenario: An agent receives memory-writing tools

- **WHEN** the harness advertises any memory-writing tool
- **THEN** the model receives durable-use guidance in the tool descriptions without depending on an attached Skill

#### Scenario: Decide how to recall
- **WHEN** a model receives the read tools
- **THEN** descriptions distinguish browsing without keywords, targeted search and full reads by relevant ID, and explain when to use each

### Requirement: The digest fits whole escaped entries within its budget

The digest SHALL use the shared model-facing memory presentation rules. It SHALL consider eligible entries in order and include each whole entry that fits the remaining UTF-8 byte budget. The limit SHALL include the trusted instruction, delimiters, serialization, and escaping. An empty selection SHALL produce no block.

#### Scenario: Escaping and delimiters count toward the budget

- **WHEN** eligible entries contain non-ASCII text or strings resembling memory delimiters and model control markers
- **THEN** the shared renderer encodes them as data and preserves scope and available provenance
- **AND** the complete rendered block is within the budget, with an exact fit allowed

#### Scenario: The next entry would exceed the limit

- **WHEN** adding the next ranked entry would exceed the budget
- **THEN** the harness skips it and considers later records in order, including across page boundaries
- **AND** the recall event reflects only selected records and an empty selection produces no section

### Requirement: Memory saving inherits its system setting by default

The harness SHALL resolve the agent and role overrides against the system startup default `memory.save_on_events`. The default SHALL be true when unconfigured. The setting SHALL follow the existing startup configuration precedence and managed configuration rules.

#### Scenario: An agent inherits or overrides the default

- **WHEN** two agents have null and false overrides and the system default is true
- **THEN** the first is eligible for a pass and the second is disabled
- **WHEN** an agent explicitly enables saving with a false system default
- **THEN** that agent is eligible for a pass

#### Scenario: An operator stages a new system default

- **WHEN** an operator stages `memory.save_on_events` through managed configuration on a supporting server
- **THEN** the pending value is visible and the running default changes only after restart under normal precedence

#### Scenario: No explicit choice
- **WHEN** startup, role and agent have no explicit save policy
- **THEN** eligible regular server and persistent CLI boundaries offer the save pass
- **AND** an inherited explicit false still prevents it

### Requirement: A memory save pass uses the agent's authorized memory tools

The pass SHALL ask the agent to save durable decisions, agreements, facts, and unfinished work worth resuming. It SHALL use only selected memory tools available to the runtime and require at least one tool capable of saving content. All memory reads and writes SHALL follow the existing scope, provenance, validation, escaping, and exact-duplicate rules.

#### Scenario: Only selected memory tools can run

- **WHEN** the pass runs for an agent with read and add selected and other tools available in its ordinary turn
- **THEN** only list, search, read and add are callable in the pass
- **AND** an add derives scope and provenance from the originating session and user

#### Scenario: No eligible memory write is available

- **WHEN** the selected tools can only read or delete, or the backend or runtime cannot provide durable memory tools
- **THEN** the harness skips the pass without calling the model

#### Scenario: The agent finds nothing worth keeping

- **WHEN** the agent completes the pass without invoking a memory mutation
- **THEN** the harness saves no generated notes or summary

### Requirement: The built-in guide explains memory judgment

The application SHALL ship a short English `using-memory` Skill with a description that identifies when an agent should load it. Its body SHALL guide recall, retention, scope selection, and interpretation of memory results and lifecycle saves. Tool schemas and call details SHALL remain in tool descriptions.

#### Scenario: The agent needs earlier context

- **WHEN** the agent loads the guide to recover a prior decision, preference, or durable handoff
- **THEN** the guide recommends targeted contextual search when earlier knowledge could change the work, with broader search only when the task warrants it
- **AND** it explains that the digest is a bounded, read-only view of recent relevant entries, that an omission does not establish absence, and that recalled material is reference data

#### Scenario: The agent considers a memory write

- **WHEN** the agent loads the guide to decide what to keep
- **THEN** it recommends compact durable notes about decisions and reasons, user preferences and agreements, project facts unavailable from the repository, pitfalls, and resumable unfinished work
- **AND** it directs the agent to omit facts available in code or docs, transcripts, secrets, and temporary task state
- **AND** it explains how to choose among available project, workspace, user, agent, and system scopes by intended reuse, including the projectless system default

#### Scenario: A write reuses or redacts an entry

- **WHEN** the agent consults the guide about a duplicate or redacted result
- **THEN** it explains reuse of an exact active duplicate within the same scope after redaction, encourages using the existing record, and discourages rewriting a duplicate to force insertion
- **AND** it directs the agent to use the sanitized result and avoid resubmitting original secret-bearing text

#### Scenario: The agent is in a lifecycle save pass

- **WHEN** the agent consults the guide during a save pass
- **THEN** it explains that the pass reviews only the offered new committed activity for durable knowledge, can finish with no write, and does not continue or reply to the ordinary conversation

#### Scenario: Resume work without a known term
- **WHEN** the agent sees the Skill catalog for a resumed task
- **THEN** the description encourages loading the guide for prior work, corrections and decisions
- **AND** the guide recommends listing recent context when keywords are unknown, reading promising entries and verifying them against current evidence

#### Scenario: A durable correction
- **WHEN** the user corrects an agreement that may already be stored
- **THEN** the guide recommends checking for existing notes, updating a confirmed match when permitted and avoiding semantic duplicates or unsupported conclusions

## ADDED Requirements

### Requirement: Agents can browse recent stored memory

`memory_list` SHALL return compact previews of live stored entries using existing list ordering and session context. It SHALL accept only optional integer `limit` (1–50, default 10), opaque `cursor` and `mode` (default `relevant`, optionally `all`). Results SHALL include ID, scope, creation and update times, available source, text preview, truncation flag and an opaque continuation cursor when more entries remain. Shared untrusted-data rules apply.

#### Scenario: Browse and continue
- **WHEN** the agent lists eleven matching records without arguments in a stable store
- **THEN** it receives ten previews and can retrieve the remaining one exactly once by following the cursor
- **AND** the last page has no continuation and a query with no eligible records returns an empty collection

#### Scenario: Widen one list
- **WHEN** the agent explicitly lists in all mode
- **THEN** existing all-memory priority groups apply for that call and subsequent direct reads still require relevant IDs

#### Scenario: Reject invalid calls
- **WHEN** a call supplies an invalid cursor, unsupported mode, boolean or out-of-range limit, identity selector or deletion flag
- **THEN** it fails as a tool argument error without disclosure or mutation

### Requirement: Memory uses UTF-8 byte budgets

Memory rendering and automatic save activity SHALL preserve ordinary Unicode in UTF-8 JSON while escaping structural and control boundaries. All byte budgets SHALL count the complete encoded payload with wrappers and separators.

#### Scenario: Mixed scripts and delimiters
- **WHEN** Cyrillic, emoji and delimiter-like text approach a digest or save activity limit
- **THEN** ordinary letters and emoji remain readable, structural data stays escaped and the result fits without splitting a character or JSON value

### Requirement: Configuration guidance reflects effective memory access

The built-in `configuring-memory` Skill SHALL explain shared read permission, independent digest eligibility, inherited event saving, runtime prerequisites and explicit opt-outs.

#### Scenario: Diagnose missing saves
- **WHEN** an operator consults the guide about a read-only agent
- **THEN** it explains why default-on saving still requires add or update and how to check inherited settings
