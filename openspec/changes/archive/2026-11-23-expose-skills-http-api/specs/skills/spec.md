# Spec Delta

## ADDED Requirements

### Requirement: Managed Skill names are checked atomically

Managed create and rename operations SHALL trim leading and trailing whitespace and compare names globally with case sensitivity. A conflicting name SHALL reject the write atomically. Internal whitespace SHALL remain significant. Existing duplicate records SHALL remain readable and editable when their comparison name is unchanged, and session snapshots SHALL retain their original values.

#### Scenario: Concurrent creates conflict
- **WHEN** two managed creates request the same unused comparison name concurrently
- **THEN** exactly one succeeds and the other reports a name conflict

#### Scenario: Trimming follows Python strip semantics
- **WHEN** a managed write supplies a name with surrounding whitespace
- **THEN** trimming removes surrounding characters in U+0009–U+000D, U+001C–U+0020, U+0085, U+00A0, U+1680, U+2000–U+200A, U+2028–U+2029, U+202F, U+205F, and U+3000
- **AND** the trimmed value is stored, and an empty result is invalid

#### Scenario: Case and internal whitespace remain significant
- **WHEN** names differ by case or internal whitespace after trimming
- **THEN** they are distinct comparison names

#### Scenario: Preserve existing duplicates
- **WHEN** legacy Skills share a comparison name and one is edited without changing that comparison name
- **THEN** the edit succeeds and all existing identities and captured session values are preserved

### Requirement: Skill deletion preserves attachment integrity

Deleting a Skill SHALL conflict while any durable agent references it, including an archived agent. Deleting a detached Skill SHALL preserve existing session captures. Attachment validation, attachment updates, deletion, and session creation SHALL prevent dangling references under concurrent operations.

#### Scenario: Delete races with attachment
- **WHEN** attachment races with deletion of the same skill
- **THEN** attachment commits and deletion conflicts, or deletion commits and attachment fails for the unknown skill
- **AND** no partial agent edit or dangling reference is stored

#### Scenario: Delete after detachment
- **WHEN** all agents have detached a skill and it is deleted
- **THEN** the live record disappears and existing session captures remain intact
