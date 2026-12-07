# Spec Delta

## ADDED Requirements

### Requirement: Summarize exec results compactly
Collapsed exec tool results SHALL show an outcome token followed by comma-separated stdout and stderr line counts instead of a stdout excerpt. The outcome SHALL be `OK`, `EXIT(<code>)`, `SIGNAL(<number>)`, or `TIMEOUT` as defined by the scenarios below. The counts SHALL appear only for streams that produced at least one line, with `(empty)` when neither stream produced a line.

#### Scenario: Successful run with output on both streams
- **WHEN** an exec result reports `exit_code=0` with two stdout lines and one stderr line
- **THEN** its collapsed label ends with `OK, stdout: 2, stderr: 1`
- **AND** the label shows no stdout content excerpt

#### Scenario: Successful run with no output
- **WHEN** an exec result reports `exit_code=0` with both streams empty
- **THEN** its collapsed label ends with `OK, (empty)`

#### Scenario: Nonzero exit code
- **WHEN** an exec result reports `exit_code=2` with one stdout line and no stderr lines
- **THEN** its collapsed label ends with `EXIT(2), stdout: 1`

#### Scenario: Signal or timeout outcome
- **WHEN** an exec result reports a signal or a timeout instead of an exit code
- **THEN** its collapsed label shows `SIGNAL(<number>)` or `TIMEOUT` in place of `OK` or `EXIT(<code>)`
- **AND** it still shows the stdout and stderr line counts

#### Scenario: Line counting ignores a trailing newline
- **WHEN** a stream contains `one\ntwo\n` or contains only empty or whitespace-only text
- **THEN** the first stream contributes `2` to its line count and the second contributes no count

### Requirement: Render expanded JSON and YAML as collapsible trees
Expanded tool results, including each exec stream, SHALL detect JSON and YAML content and render it as an interactive tree instead of literal text. Every object, array, or mapping node SHALL be collapsible and expandable independently by pointer and keyboard. A detected document SHALL keep all scalar values readable while collapsed ancestors hide only their nested children.

#### Scenario: Exec stdout is a JSON object
- **WHEN** an exec stdout stream contains a JSON object such as `openspec ... --json` output
- **THEN** the expanded result shows the object as a tree with collapsible nodes
- **AND** expanding a node reveals its keys and values

#### Scenario: A tool result is a YAML document
- **WHEN** a tool result parses as a YAML document
- **THEN** the expanded result shows the document as a tree with collapsible nodes

#### Scenario: Nested nodes start in a readable state
- **WHEN** a large structured document has several nesting levels
- **THEN** top-level nodes are visible and deeper nodes can be revealed one level at a time

### Requirement: Render expanded Markdown with collapsible headings
Expanded tool results that are detected as Markdown SHALL render through the shared safe Markdown renderer. Heading sections SHALL be collapsible and nested by heading level so collapsing a heading hides its body and its lower-level subsections.

#### Scenario: A Markdown tool result has nested headings
- **WHEN** a tool result contains a document with `#`, `##`, and `###` headings and body text
- **THEN** the expanded result renders the headings and body as Markdown
- **AND** collapsing a `##` heading hides its body and `###` subsections but not the parent `#` section

#### Scenario: Unsafe Markdown content
- **WHEN** a Markdown tool result contains raw HTML, a remote image, or an unsafe link
- **THEN** the raw markup does not execute, the image does not load, and the link keeps the existing safe-link behavior

### Requirement: Preserve raw tool result text when detection fails
The WebUI SHALL keep tool result text readable as literal text when it is not detected as JSON, YAML, or Markdown or when parsing fails. Detection and rendering SHALL NOT alter the stored result, drop content, or imply success for an unclassified result.

#### Scenario: Malformed structured content
- **WHEN** a tool result begins like JSON or YAML but cannot be parsed
- **THEN** the expanded result shows the original text literally

#### Scenario: Plain text result
- **WHEN** a tool result is ordinary non-Markdown text
- **THEN** the expanded result keeps its line breaks and whitespace as before

## MODIFIED Requirements

### Requirement: Preview compact tool activity
The WebUI SHALL display readable tool argument previews and non-exec result previews as literal text in their disclosure labels when suitable. Exec results SHALL use the dedicated outcome-and-count summary instead. Each preview SHALL fit one line, with ellipsis when shortened and the trailing chevron visible. Expanded rows SHALL expose the full available content.

#### Scenario: A call and its result have short values
- **WHEN** a tool call contains a short command or path and a non-exec result is short plain text
- **THEN** the call shows the command or path and the result shows its text in their respective labels
- **AND** expanding either row shows the complete arguments or result respectively

#### Scenario: A result has no useful short preview
- **WHEN** a result is empty or contains structured output that has no useful plain-text preview
- **THEN** the result still has an identifiable row with its full available output on disclosure
