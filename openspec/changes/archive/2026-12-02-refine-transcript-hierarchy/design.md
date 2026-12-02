# Design

## Context

`Chat.tsx` renders history as role-labeled articles and independently renders live model steps and tool disclosures. The live reducer stores a result on its call entry, which can place the result before intervening activity. Stored results carry `tool_call_id`. The structured question planner already uses call IDs to reconstruct question history from persisted messages. The session participant list supplies display names, and stored and streamed messages supply author identities.

## Goals / Non-Goals

**Goals**

- Keep one chronological document with readable prose and independently expandable activity in both live and stored views.
- Let the transcript group adjacent contributions visually while preserving the identity and position of each message.

**Non-Goals**

- Personalized avatar settings, an activity panel, and a combined summary of all turn activity.
- API, storage, inference, or tool execution changes.

## Decisions

### Highlight user messages within the document

Keep the palette's user background as a band across the transcript content width, including for a message awaiting persistence. Use the base document surface for agent prose and activity. Preserve the shared prose measure, type size, and left edge, and use a readable foreground on each background. Keep spacing between contributions and indent auxiliary rows by one level. Use a shared icon column so `Result` aligns with the call label. Preserve full-width details, code blocks, and tables within the available space.

```text
ok

[Bot] Writer
  [Lightbulb] >
  [Wrench]    exec: uv run script --arg1 -- arg2 >
  [ArrowDownToLine] exec: Change archived. >

Archive succeeded. Let's verify openspec list.
  [FileText]
```

Use the installed Lucide `Bot`, `Lightbulb`, `Wrench`, and chevrons. Keep the user author label available to assistive technology. Match assistant author kind and ID to session participants and fall back to the neutral Agent label. Render the heading once at the start of adjacent activity from the same agent. A user contribution or a different assistant author starts a new heading. Confirmed and draft authors use the same display rule.

### Share row presentation across stream and history

Drive both views through the same row presentation, keeping the existing order of assistant content parts, persisted messages, and stream events. Represent a result at its own arrival position in the live sequence and associate it by call ID. Keep the call name visible in a result label when intervening activity makes the pairing unclear. Keep unmatched results visible as standalone result rows. Use source message and call identities where available to reconcile drafts, preserve independent disclosures, and prevent duplicate rows at history refresh. Retain the existing structured question card rendering and placement.

Use independent, keyboard-operable disclosures with native browser titles and accessible names. Thinking uses a lightbulb and chevron. Expanded Thinking shows the literal reasoning text with line breaks. Skip the control when the reasoning contains only whitespace. Generation details use a document icon. Tool calls and results pair distinct icons with names and previews. Where text is visible, the chevron follows the label or clipped preview and stays visible on narrow screens. Auxiliary text retains readable contrast. Generation details are attached to the generation that produced the metadata. A CSS opacity animation gently pulses the current live Thinking icon while reasoning is active, and reduced-motion users see a static icon.

### Use short literal previews

Use `command` for an exec call, and an unambiguous short string such as a file path for known tools. Keep complex argument objects in the expanded JSON. For results, use short plain text or the first meaningful line when it can stand on its own. For the built-in exec result format, use a meaningful stdout line when available and expose a nonzero exit, signal, or timeout as a visible outcome when the envelope identifies it. Use a label-only row for empty or ambiguous values. Preserve full output in the disclosure and avoid interpreting arbitrary tool text as a status. Render previews as text and clip to the available width with an ellipsis.

## Risks / Trade-offs

- Adjacent calls can complete in a different order. Preserve arrival order and use a call-specific label when visual proximity would be ambiguous.
- The current stream reducer associates results with existing calls, so replay or persistence transitions can expose partial data. Verify late and unmatched results, multiple authors, and duplicate suppression with the existing reducer and chat tests.
- Tighter activity styling can reduce legibility or overflow on mobile. Check all configured palettes for contrast and verify indentation, chevron visibility, and keyboard operation at narrow widths.
