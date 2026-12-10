# built-in-documentation Specification

## Purpose

Compile application-owned Markdown documentation at package build time into a versioned, read-only memory artifact that ships with the server.

## Requirements

### Requirement: The documentation corpus is curated at build time

The package build SHALL compile documentation from explicit sources in a build manifest. Sources SHALL be repository Markdown documents or globs. Changes, archives, generated output, empty files, and unlisted sources SHALL be excluded. The build SHALL fail when a selected source cannot be read as UTF-8 or is not classified into at least one audience.

#### Scenario: Curated sources compile

- **WHEN** the manifest selects the application README, guides, and capability specs
- **THEN** the build emits one documentation artifact containing chunks from exactly those sources
- **AND** unlisted changes, archives, generated output, and empty files contribute no chunks

#### Scenario: An unclassified source fails the build

- **WHEN** a selected source has no file default and no section override for its content
- **THEN** the build fails and identifies the source path
- **AND** no package artifact is published

### Requirement: Documents are chunked by heading

Each selected document SHALL be split into chunks at Markdown headings. A chunk SHALL carry the document path, document title, heading path, and an order index. Chunking SHALL NOT split fenced code blocks. Repeated heading paths SHALL receive an occurrence index. A document with no heading SHALL produce at least one chunk under its document title.

#### Scenario: Nested headings become addressable chunks

- **WHEN** a document contains nested headings and fenced code blocks
- **THEN** each heading section becomes a separate chunk
- **AND** code fences remain inside their section and are not split

#### Scenario: Repeated headings remain distinct

- **WHEN** a document contains the same heading path more than once
- **THEN** each occurrence receives a distinct occurrence index in its identity

#### Scenario: A document without headings is still indexed

- **WHEN** a selected document has no Markdown heading
- **THEN** it produces at least one chunk whose heading path is the document title

### Requirement: Every chunk declares its audiences

Every chunk SHALL carry a nonempty set of audiences. The build SHALL support at least `user` and `developer`. A chunk MAY carry both. A file default SHALL apply to all its chunks, and a section override SHALL replace it for the named heading path and its descendants.

#### Scenario: A file default applies

- **WHEN** a selected document declares a default audience and no section override
- **THEN** every chunk from that document carries the default audience

#### Scenario: A section override replaces the default

- **WHEN** a section declares a different audience from its file default
- **THEN** that section and its descendant sections carry the override
- **AND** sibling sections retain the file default

#### Scenario: A chunk can serve both audiences

- **WHEN** a chunk declares both `user` and `developer`
- **THEN** it remains one chunk with one text and one identity

#### Scenario: A chunk without an audience fails the build

- **WHEN** a chunk has no default and no override audience
- **THEN** the build fails and identifies the source path and heading

### Requirement: Chunk identity follows document structure

A chunk ID SHALL be derived from the document path and heading path, not from its text. Editing chunk text SHALL preserve the ID. Renaming a heading or moving a document SHALL produce a different ID. The same chunk selected by multiple audiences SHALL keep one ID.

#### Scenario: A text edit preserves identity

- **WHEN** a rebuild changes only the text of an existing chunk
- **THEN** the chunk keeps its previous ID

#### Scenario: A heading rename or document move changes identity

- **WHEN** a heading path changes or a document moves to another path
- **THEN** the affected chunks receive new IDs

#### Scenario: Multiple audiences reuse one identity

- **WHEN** one chunk is available to both audiences
- **THEN** both selections resolve to the same ID and text

### Requirement: The artifact is deterministic and versioned

The build SHALL emit a JSONL entries file and a JSON manifest. The manifest SHALL identify the format version, source revision, content hash, and the number of chunks per audience. Rebuilding unchanged sources SHALL produce identical entries and manifest. The artifact SHALL be package data and SHALL NOT require source control.

#### Scenario: A rebuild is identical

- **WHEN** the build runs twice against unchanged sources
- **THEN** the entries file and manifest are identical

#### Scenario: The manifest describes the artifact

- **WHEN** an artifact is produced
- **THEN** its manifest reports the format version, source revision, content hash, and chunk counts per audience

#### Scenario: The artifact ships with the package

- **WHEN** an installed server package is built
- **THEN** it contains the documentation artifact as package data

### Requirement: The build rejects unsafe or malformed content

The build SHALL reject invalid UTF-8, documents or chunks above configured size limits, unclassified chunks, and recognized secrets. It SHALL identify the failing source without echoing the matched secret value. A package build SHALL fail when validation fails.

#### Scenario: A recognized secret blocks the build

- **WHEN** a selected document contains a recognized secret
- **THEN** the build fails and names the source without printing the secret

#### Scenario: Invalid encoding or an oversized chunk blocks the build

- **WHEN** a selected document is not valid UTF-8 or exceeds a configured size limit
- **THEN** the build fails and identifies the source

### Requirement: The runtime loads documentation read-only

The server SHALL load the packaged artifact at startup without writing to the user memory database. A missing or invalid artifact SHALL leave stored memory available and SHALL omit the `built-in-documentation` capability. Replacing the package SHALL replace the documentation content without a memory migration.

#### Scenario: A valid artifact becomes available

- **WHEN** the server starts with a valid documentation artifact
- **THEN** the artifact is available to memory reads
- **AND** the server advertises `built-in-documentation`

#### Scenario: A missing or invalid artifact degrades safely

- **WHEN** the artifact is absent, unreadable, or fails validation
- **THEN** stored memory remains available
- **AND** the server omits `built-in-documentation`

#### Scenario: An upgrade replaces the corpus

- **WHEN** a server starts from a newer package with a different artifact
- **THEN** reads use the new documentation content
- **AND** no user memory database migration runs
