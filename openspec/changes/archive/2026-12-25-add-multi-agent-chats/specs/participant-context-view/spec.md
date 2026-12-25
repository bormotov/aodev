# Spec Delta

## ADDED Requirements

### Requirement: Independent answers to one message
For every inference, continuation, summary and history estimate serving a selected turn, the view MUST exclude peer contributions to the same user message before labeling or counting speakers. It SHALL retain the acting participant's own current exchange. From the next ordinary user message onward, previous visible contributions SHALL follow normal perspective rules even for participants previously unselected.

#### Scenario: Second participant calls a tool
- **WHEN** A has answered and B calls a tool and resumes after approval on the same question
- **THEN** neither B's initial request nor its continuation or compacted context reveals A's answer or an author label caused by it
- **AND** B sees its own complete tool exchange and the user can read A's committed answer

#### Scenario: Next question
- **WHEN** B and previously unselected C answer the next message
- **THEN** both can see A's previous visible reply, C also sees B's previous visible reply and neither receives another participant's private records
