# Spec Delta

## ADDED Requirements

### Requirement: Render GitHub-flavored Markdown tables
Assistant Markdown SHALL render GitHub-flavored Markdown tables as semantic table elements with a header row and body rows instead of literal pipe text. A table SHALL use the available content width, and a table wider than its container SHALL scroll horizontally inside the transcript without widening the page or shrinking running prose.

#### Scenario: Read an authored table
- **WHEN** an assistant reply contains a GFM pipe table with a header separator row
- **THEN** each authored row renders as a table row with its header and body cells in the original column order
- **AND** the pipe characters and separator row are not shown as prose

#### Scenario: View a table in a narrow window
- **WHEN** a rendered table is wider than the available content width
- **THEN** the table keeps its columns and scrolls horizontally inside the transcript
- **AND** surrounding prose keeps its reading measure and the page does not scroll horizontally

#### Scenario: Read a table in a Skill body
- **WHEN** a Skill body or install preview contains a GFM table
- **THEN** it renders as a table under the same safe Markdown policy as assistant output

### Requirement: Support standard GFM extensions under the safe Markdown policy
The WebUI SHALL parse the standard GitHub-flavored Markdown extensions, including strikethrough, autolinks and task lists, in every surface that uses the shared safe Markdown renderer. These extensions SHALL preserve the existing restriction on raw HTML, remote images and unsafe link schemes.

#### Scenario: Read strikethrough and an autolink
- **WHEN** an assistant reply contains struck text and a bare URL
- **THEN** the struck text renders with strikethrough
- **AND** the URL becomes a link that opens in a new tab with `noopener noreferrer`

#### Scenario: Read a task list
- **WHEN** an assistant reply contains a GFM task list
- **THEN** each item renders as a list item with a disabled checkbox reflecting its checked state
- **AND** the checkbox is not interactive

#### Scenario: Unsafe content in a supported extension
- **WHEN** a table cell or another GFM construct contains raw HTML, a remote image or an unsafe link
- **THEN** the markup cannot execute, the image does not load and the link does not navigate to the unsafe scheme
