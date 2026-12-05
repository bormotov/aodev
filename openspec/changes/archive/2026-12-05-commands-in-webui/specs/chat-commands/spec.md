# Spec Delta

## ADDED Requirements

### Requirement: Persist template invocation display metadata
New template turns SHALL persist the command line and display annotations with the expanded user message at admission. Authorized message history SHALL expose this metadata as an optional addition to template provenance. The annotations SHALL identify inserted argument spans and the positions for display markers when invoked without arguments.

#### Scenario: Preserve the submitted line
- **WHEN** command-aware input admits a template invocation with quotes, whitespace, or non-ASCII arguments
- **THEN** message history returns the exact submitted command text and the argument locations corresponding to the final stored prompt
- **AND** the stored user text and the prompt used by inference contain only the normal template expansion

#### Scenario: Structured invocation has no typed command line
- **WHEN** a caller admits a template using a structured name and argument string
- **THEN** message history returns the equivalent slash line using that name and argument string, along with the same expansion annotations

#### Scenario: Expand without arguments
- **WHEN** a template is admitted with absent or whitespace-only arguments
- **THEN** the metadata identifies every argument placeholder position, or the normal argument append position when the template contains no placeholders
- **AND** display markers appear only in the presentation and are omitted from the stored prompt

#### Scenario: Read older messages or other command surfaces
- **WHEN** message history contains a template message predating the display metadata
- **THEN** its original provenance and expanded text remain readable with display metadata omitted
- **AND** command invocation history, command events, and invocation receipts continue to omit raw command arguments and the original template command line
