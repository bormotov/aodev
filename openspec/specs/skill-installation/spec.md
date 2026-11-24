# skill-installation Specification

## Purpose

Users can install reviewed Skill instructions and referenced text from a versioned repository into an existing Skill destination.

## Requirements

### Requirement: A GitHub link identifies one Skill at an immutable revision

Installation SHALL accept public HTTPS GitHub repository, folder, and Markdown Skill file links. It SHALL resolve the requested revision, or the default branch for a repository link, to a commit and bind all source reads to that commit. The entry SHALL be valid UTF-8 Markdown with a nonblank Skill name and description.

#### Scenario: A repository or folder has a Skill entry
- **WHEN** a folder or repository root contains SKILL.md
- **THEN** that entry is selected

#### Scenario: A repository organizes Skills in subdirectories
- **WHEN** a repository link has no root entry
- **THEN** the only discoverable SKILL.md is selected if exactly one exists within the supported search limits
- **AND** missing, multiple, or inconclusive results require a more specific link before preview

#### Scenario: A file link pins a named revision
- **WHEN** a user submits a GitHub Markdown file link at a branch, tag, or commit
- **THEN** the selected file and all eligible references are read from the same resolved commit

### Requirement: Installation collects referenced text within the Skill directory

The bundle SHALL contain the entry as SKILL.md and eligible referenced text at its original relative paths. References SHALL follow Markdown links and explicit relative file paths in inline code, including references in eligible Markdown companions. Paths SHALL resolve to regular files within the source Skill directory.

#### Scenario: Linked reference material
- **WHEN** the entry links to a Markdown guide that links to another eligible text file within the Skill directory
- **THEN** both are in the preview and an unreferenced file is absent

#### Scenario: Skipped files
- **WHEN** a reference identifies a script, executable, binary, symlink, submodule, missing file, unsafe path, or unsupported file type
- **THEN** the preview lists the skipped reference with its reason
- **AND** the bundle excludes that reference

#### Scenario: External references and unsafe source requests
- **WHEN** content links to external resources or the user supplies an unsupported repository link
- **THEN** external references are skipped with a warning without requesting their URLs, and unsupported source links are rejected

### Requirement: Installation preview binds content to an eligible destination

Preview SHALL show the normalized name, description, full body, source link, resolved commit, selected destination, file manifest, and skip warnings before any destination changes. The system store and, when available, the active workspace directory SHALL be selectable. The workspace target SHALL use its opaque ID.

#### Scenario: Preview or cancel
- **WHEN** a user previews a Skill and cancels or lets the preview expire
- **THEN** the managed store and workspace files are untouched, and cancellation or expiration prevents later confirmation of that preview

#### Scenario: Ineligible workspace
- **WHEN** there is no eligible active workspace or the client supplies a different workspace ID, filesystem path, or project as a target
- **THEN** preview fails without writing a Skill

### Requirement: Installation confirmation applies only the reviewed bundle

A confirmation SHALL apply the unexpired preview belonging to the current viewer and shall use exactly its destination and reviewed content. A successful commit SHALL save the Skill and provenance together. Failed confirmation SHALL leave the prior Skill intact. Repeating a successful confirmation SHALL return its existing result without writing again.

#### Scenario: The source branch moves after preview
- **WHEN** the source branch advances before confirmation
- **THEN** only the previewed revision and file contents are installed

#### Scenario: The destination changes during review
- **WHEN** an existing match changes, a new conflict appears, or the selected workspace becomes ineligible after preview
- **THEN** confirmation fails and requires a fresh preview

### Requirement: Replacing an existing Skill requires separate consent

The system SHALL compare normalized names case-sensitively within the selected target. A replaceable conflict SHALL identify the existing Skill and show workspace paths that will be removed or overwritten. Replacement SHALL require explicit consent for that previewed conflict. An ambiguous conflict SHALL identify the matches and require resolution before installation.

#### Scenario: Same Skill name in another target
- **WHEN** the selected target lacks a Skill with the normalized name and the other target has one
- **THEN** confirmation can create a new Skill in the selected target without affecting the namesake

#### Scenario: User replaces a managed Skill
- **WHEN** a user explicitly confirms replacement of the single matching managed Skill
- **THEN** the new content, imported files, and provenance are saved under the existing Skill ID and agent attachments remain valid

#### Scenario: User replaces a workspace Skill
- **WHEN** a user explicitly confirms replacement of the single matching writable workspace Skill
- **THEN** the existing workspace Skill reference resolves to the new package
- **AND** files outside the reviewed replacement remain intact

#### Scenario: User declines or cannot resolve a conflict
- **WHEN** a user cancels or attempts to confirm a conflict that has no eligible replacement
- **THEN** the system preserves every existing Skill
