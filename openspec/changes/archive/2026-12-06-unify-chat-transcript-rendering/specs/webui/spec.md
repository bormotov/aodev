# Spec Delta

## MODIFIED Requirements

### Requirement: Continuous assistant text

Consecutive text deltas within a single uninterrupted run of one assistant response SHALL form one text part. The streamed and stored transcript SHALL render adjacent assistant text fragments in that run as one Markdown block, preserving the original characters and authored Markdown structure. Message, step, author, reasoning, tool activity, and other typed content boundaries SHALL keep distinct prose runs separate wherever those boundaries are available in the transcript data.

#### Scenario: Render a single paragraph from fragments

- **WHEN** several text deltas form a single paragraph with no authored Markdown break
- **THEN** the streamed draft and the stored reply each display one paragraph with the original text
- **AND** the assembled assistant message contains one text part for that run

#### Scenario: Preserve authored structure

- **WHEN** an assistant reply contains an explicit Markdown paragraph break and then alternates between prose and reasoning in one step
- **THEN** the authored paragraphs are visible as they arrive
- **AND** each Thinking row stays between the prose runs that surround it during streaming and in saved history

#### Scenario: Keep consecutive messages from one author separate

- **WHEN** consecutive assistant steps by the same author end and begin with prose
- **THEN** the last prose block of the earlier message and the first prose block of the later message remain separate in the live and stored transcript
- **AND** the contribution retains a single author heading

## ADDED Requirements

### Requirement: Keep transcript layout stable when a turn settles

The live and stored transcript SHALL apply the same spacing and indentation to equivalent ordered content blocks and message boundaries. When reconciliation supplies equivalent content, the visible block sequence, paragraph count, and distances between blocks SHALL remain stable at the same transcript width and disclosure state.

#### Scenario: Reconcile a multi-paragraph turn with tool activity

- **GIVEN** a fixed viewport width and a turn with fragmented assistant prose, authored paragraphs, a Thinking row, a tool call with its linked result, and a follow-up reply
- **WHEN** the streamed and acknowledged blocks are replaced by equivalent saved messages
- **THEN** the same paragraphs and disclosures appear once each in the same order and at the same block boundaries
- **AND** indentation and vertical gaps between the corresponding visible blocks match before and after reconciliation

#### Scenario: An authoritative response differs from its draft

- **WHEN** an authoritative message supplies changed content or a boundary absent from the deltas
- **THEN** the transcript displays that message's structure and content in place of the matching draft
