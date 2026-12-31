# Spec Delta

## MODIFIED Requirements

### Requirement: Skill request remains ordinary conversation text

A selected Skill SHALL affect the visible opening user message and launch provenance only. The agent SHALL retain its ordinary Skill catalog, permissions, tool access and discretion to call load_skill. Selection alone SHALL NOT force a load, inject instructions into later turns, pin a Skill during compaction or grant extra access. Actual loads SHALL follow ordinary participant retention rules. Existing task history and direct relation references SHALL follow their usual context rules.

#### Scenario: Continue with another Skill

- **WHEN** the initial message requests Explore and a later turn calls for Propose
- **THEN** the agent can use any normally available Skill, including Propose, without a mode change or special override
- **AND** no launch-specific instruction is reapplied after compaction or restart

#### Scenario: Requested and loaded Skills differ

- **WHEN** Run requests Explore but the agent actually loads only Propose
- **THEN** later turns including after compaction retain Propose while eligible and do not automatically load Explore
- **AND** launch history continues to record Explore as requested

#### Scenario: No load

- **WHEN** the initial message requests a Skill and the agent never loads it
- **THEN** later prompts contain no automatically restored body for that request
