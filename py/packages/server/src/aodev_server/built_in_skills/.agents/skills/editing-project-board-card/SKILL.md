---
name: editing-project-board-card
description: Load when proposing a change to an existing card on the current project's board.
---

# Editing a project board card

Read the current card with `project_board_inspect`. Identify the fields that should change and preserve unrelated requirements and context. Call `project_board_update` with the card ID, a reason and only the changed fields. Send a null description to clear it. Choose the type from the values offered by the tool.

Write the reason as one short phrase in the user's language. Summarize the part of the discussion that explains the change. Keep the transcript out of the reason.

The user must approve the exact comparison using the approval action in chat. Chat assent and answers to informational questions do not authorize the change. A denial ends the attempt. Wait for new user direction before proposing it again. If a proposal becomes stale, reread the card and reconsider the change before requesting a fresh review.

Relationships are not card fields. Use `project_board_link` and `project_board_unlink` for them. Adding a prerequisite to an existing card and removing any link each open their own exact review; relatedness and provenance alone apply directly. Keep the card edit review and the relation review separate, and never describe a link change as an edit.
