# Spec Delta

## ADDED Requirements

### Requirement: The harness redacts secrets in memory writes

The shared harness write boundary SHALL scan supplied entry text on every add and text update, including agent tools, lifecycle saves and HTTP writes. It SHALL replace recognized secrets with deterministic placeholders identifying their kind before text reaches persistence or indexing. It SHALL preserve text outside the matched spans. Metadata-only updates and reads SHALL leave existing text as stored.

#### Scenario: A write contains multiple secrets

- **WHEN** an add or update supplies text containing recognized secrets of several kinds
- **THEN** persisted text contains typed placeholders for each secret and preserves the surrounding text
- **AND** full-text indexing uses the sanitized text and a subsequent read returns that text

#### Scenario: A lifecycle save invokes a write tool

- **WHEN** the lifecycle save pass submits recognized secret text through an authorized memory tool
- **THEN** the tool uses the same redaction and reporting behavior as an ordinary turn

#### Scenario: Metadata-only update of a historical entry

- **WHEN** a client changes only the metadata of an entry that predates redaction
- **THEN** the existing text is retained and the write reports no text redaction

### Requirement: Memory redaction uses declarative rules

The harness SHALL load detection rules from data that can be extended without detector code changes. The default catalog SHALL cover common key and token formats, multiline private key blocks, credentials in URLs and connection strings, and password assignments. If the detector cannot safely process a supplied text, the harness SHALL fail the write with a safe error before storing it.

#### Scenario: A rule is added to the catalog

- **WHEN** a valid rule using the supported rule format is added and loaded
- **THEN** writes recognize that rule's matches and report its kind without changing detector code

#### Scenario: Sanitization is unavailable

- **WHEN** a text write cannot be safely processed by the detector
- **THEN** no entry is created or changed and the write error omits the supplied text and matched values

#### Scenario: Clean text or existing placeholders

- **WHEN** a caller submits text containing no recognized raw secret
- **THEN** its text is preserved and the write reports no redaction, including when the text contains placeholders from an earlier write

### Requirement: Memory write outcomes report safe redaction details

When redaction occurs, the harness SHALL return the unique detected kinds for that write attempt, including on duplicate reuse. Agent write-tool results SHALL say that the text was redacted and direct the agent to use the returned entry. Memory write results, errors and diagnostics SHALL omit matched values from the supplied entry text.

#### Scenario: A write tool detects repeated instances of a kind

- **WHEN** `memory_add` or `memory_update` redacts several secrets of one kind
- **THEN** the result identifies that kind once and presents the sanitized entry through the existing escaped memory block
- **AND** the tool result advises the agent to use the returned entry and skip resubmitting the original text

#### Scenario: A memory write is logged

- **WHEN** a memory text write is diagnosed during success or failure, including at debug level
- **THEN** memory write diagnostics contain no matched secret value

### Requirement: HTTP memory writes expose redaction in the response header

Successful v2 memory creates and text updates SHALL return `Memory-Redacted-Kinds` when redaction occurs. Its value SHALL be a comma-separated list of unique kind identifiers in lexical order. The header SHALL be omitted when the write detects no secret. Existing response bodies and status codes SHALL be preserved, and the header SHALL be exposed to permitted cross-origin callers when CORS is enabled.

#### Scenario: A v2 create reuses redacted text

- **WHEN** either v2 create operation receives secret text whose sanitized form matches an active entry in the resolved scope
- **THEN** the response is `200` with the existing entry and a header reporting only the kinds detected in this request

#### Scenario: A v2 create or patch writes redacted text

- **WHEN** either v2 create operation makes a new entry, or the v2 patch operation replaces entry text, and redaction occurs
- **THEN** the successful response contains the sanitized entry and the redaction header
- **AND** a subsequent read returns the sanitized entry without a write notice

## MODIFIED Requirements

### Requirement: Adding identical active memory is idempotent within a scope

Add SHALL atomically match exact text after redaction and scope kind plus binding ID against active entries. It SHALL return an existing match unchanged and insert only when no match exists. If several matches exist, it SHALL return the earliest by creation time, then by opaque ID in ascending order.

#### Scenario: Simultaneous duplicate adds

- **WHEN** concurrent adds submit identical text under the same derived scope with different source or metadata and no active match exists
- **THEN** exactly one entry is created and both adds return that entry with the winning write's original provenance, metadata, and timestamps

#### Scenario: Different scope, different text, or a deleted match

- **WHEN** only a deleted entry matches exactly, or active matches differ in text after redaction or scope kind or binding
- **THEN** a new entry is created
- **AND** text comparisons preserve differences in case, whitespace and Unicode normalization in the sanitized text

#### Scenario: Multiple active entries already match

- **WHEN** an add encounters multiple active matches due to prior writes or edits
- **THEN** it returns the earliest entry, using ascending ID to break a timestamp tie, and preserves every existing entry

#### Scenario: Distinct secrets produce identical sanitized text

- **WHEN** two adds in the same scope differ only in a recognized secret value of the same kind
- **THEN** both return the same stored ID and each reports redaction for its own input
