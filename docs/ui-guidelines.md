# WebUI guidelines

## Information placement

Give each datum a home. Show primary information where users act on it. Use quieter text for secondary context and disclosure controls for technical detail. Repeat information when two contexts support different actions, such as finding a session in the sidebar and renaming it in the conversation header.

| Information | Where it belongs |
| --- | --- |
| Session title | Primary label in the sidebar and editable title in the conversation header |
| Agent name and reusable settings | Agents management page; selected agent in New chat; session's current agent settings in conversation Details |
| Configured agent identity | Conversation header, matched to the session's agent participant label, with the agent ID as fallback |
| Participants | Second line in the sidebar and chips in the conversation header, when the API supplies names |
| Message count and last activity | Secondary text in the sidebar and conversation header |
| Backend | Backend for the next message on the composer chip, and configuration in Details |
| Session panel, project board and OpenSpec | The conversation header opens available panel tabs. The project name and Board shortcut in the sidebar open project tabs without selecting a conversation. |

Project board task types and Run controls appear only when the server advertises
`project-board-runs`. Keep the type selector labelled and keyboard-operable. Run opens a
shared dialog with an empty project roster or the current chat's memberships and roles. Provide
explicit Add and Remove controls and show the allowed member count. Explain a blank card description beside
the disabled Run action. Keep retry errors and stale type conflicts beside the dialog controls;
history links must identify unavailable chats without presenting dead links. Gate Ideas on
`scenario-runs-ideas`, Review on `scenario-runs-review` and Debate on `scenario-runs-debate`;
omit unsupported scenario controls and fields. With `task-result-history`, show a sole executor
on the collapsed card and count each group as one worker. Show the ordered roster, origin, start
time, available chat and any distinct initiator in the expanded details. Keep the first taker
secondary and label the result author separately. Mark only zero-worker In progress cards
as **No active workers**, and use the shared Finish dialog with explicit target selection, a required
summary, Finish before Cancel and conflict text preservation. Identify Finish choices by executor,
origin and start time. Use a short distinguishing worker ID when those labels coincide.
Keep results newest first with textual
outcomes, attribution, summaries and separate accessible document and conversation access; load
history only on expansion and preserve legacy direct Finish without inferring worker or history UI. For Review, keep the holder and round-limit
controls beside the participant picker, require a holder after removals and keep the attachment
as reference material. For Debate, keep the round-limit control beside the participant picker,
omit holder and proposal controls, and stage human closures, constraints and questions in the
chat with a visible warning that only Continue saves them.
| Backend settings | System Backends tab: the list selects the backend and the detail shows its settings |
| Session ID | Conversation Details with a copy action, plus Copy session ID in the header menu |
| Reusable Skill names, descriptions and Markdown instructions | Skills management page; Agent attachment selector; current agent values in conversation Details |
| Creation time, full activity time, system prompt and maximum steps | Conversation Details, with full activity time also available from the short timestamp |
| Server implementation, version and capabilities | System |
| Runtime inventory (storage, memory, tools and sanitized startup configuration) | System, shown as compact rows and escaped text when the server advertises `system-inventory` |
| Connection state | Sidebar footer by System |

Use backend IDs as labels where the API supplies those IDs. Leave participant names out when the API only supplies a configuration reference, and use a generic composer placeholder such as “Message”. Use “Session default” on the composer backend chip if the session backend is unavailable.

## Settings relationships

Show configurable relationships and direct membership from both sides. Keep the control where the
relationship is set or assigned. In the saved resource's settings, show the objects that directly
reference it or belong to it. Use saved data and the server's capability and visibility rules.

Give each nonempty group a descriptive heading with the full count and show all related names in a
read-only list. Give archived or explicitly unavailable entries a gray dot with an accessible
status label. Keep load failures local to the affected group so settings remain usable.

Update the [settings relationship map](web-ui.md#settings-relationship-map) when adding, changing
or removing a relationship. Record where it is set or assigned and where the reverse view appears.

## Typography, spacing and color

- Use the system font stack and shared type tokens. Interface text is 14px, message prose 15px, secondary text 13px and page titles 16px semibold at the default browser text size. Use monospace for code and identifiers. Apply the shared line heights.
- Use the 4px spacing grid for gaps and padding. Use the base and raised surfaces with subdued one-pixel borders. Use spacing and alignment to group content. Keep list rows unboxed.
- Use the system light or dark preference. Reserve the accent for primary actions, selection and visible focus. Use muted text for secondary information and check WCAG AA contrast in both themes.
- Let users resize the expanded desktop session sidebar with its separator. Keep a 260px default, bounded minimum and maximum, a visible focus and drag state, and a remembered width. Do not show the resize control while the sidebar is collapsed or when it is the narrow-screen drawer.
- Put project-scoped tools in the session panel beside the conversation. Its open state and selected tab belong to the session; an item inside a tab belongs to the address. Resize the panel with the same separator semantics as the sidebar (arrow keys; Home or a double-click restores the default) and remember the width on the device. At narrow widths open it as an overlay drawer that closes on Escape or overlay activation and returns focus to its opener; dismissal must not add a history entry. When a stored tab is unavailable, treat the panel as closed without rewriting the stored tab, and offer no panel control when no tab is available.
- Let message rows and rich blocks use the available content width. Apply the 120ch reading measure to running prose.

## Project view and Session view

Choose the view where the feature enters the workspace or conversation. Keep that context
as the available width changes.

| | Project view | Session view |
| --- | --- | --- |
| Purpose | Browse and organize project resources independently of a conversation. | Work with agents in the open conversation. |
| Space and navigation | Use workspace width to keep related items visible beside the selected detail. Stack the list above the detail on narrow screens. | Keep space for the conversation and reveal detail progressively. Use the panel drawer on narrow screens. |
| Actions | Place project actions beside their resources. Browsing requires no selected chat. | Add eligible actions for the current conversation through its normal submission flow. |
| Board | Arrange columns side by side and open cards from their project links. | Stack columns inside the panel and offer Take into chat where available. Share card content and the Run and Finish dialogs across both views. |
| OpenSpec | Keep Current and Archived navigation beside the document on wide screens. | Use compact list-to-detail navigation with commands for the current chat and refresh on `openspec.updated`. |

Share data reads, status meanings, terminology, symbols, content rendering and operation logic.
Keep resource identity across context-specific links and restore selections on reload. Browser
Back should walk route selections. For OpenSpec, share compatibility notices, artifact statuses,
safe Markdown, explicit refresh and literal link copying for current and archived selections.

Keep controls reachable in document order when panes stack. Provide visible focus, accessible
names for icon controls and explanations for disabled commands. Test shared behavior in both
hosts and review wide and narrow layouts in both themes. Exercise keyboard navigation, focus
after opening and returning, and long content. Verify project browsing independently of chat
and session actions in the current conversation.

## Labels, counts and activity

- Display an em dash for a missing session title and give links and edit controls a meaningful accessible name. Omit optional metadata that the API did not supply.
- Format numbers and choose plural forms with `Intl`, for example “1 message” and “2 messages”. Keep interface strings in `web/src/strings.ts`.
- Use the session’s `updated_at` for sorting and the compact last-activity label. Show the local time for Today, “Yesterday” for the previous day, an abbreviated weekday for the seven dates preceding Yesterday and a date for Older. Put the full timestamp in a tooltip and in Details. Show `created_at` in Details. Group the sidebar by stored project, not by date, with projectless sessions in a final section.

## Controls and disclosure

- Use links for navigation and buttons for actions. Give icon-only buttons accessible names and use shared states for hover, focus, selection and disabled controls.
- Use a tooltip for a short supplement such as a full timestamp or an icon explanation. Make it available on keyboard focus. Put essential labels and actions directly on accessible controls.
- Use a popover for short contextual details or a few related actions, such as conversation metadata and its copy action. Use a details panel for longer content that needs room or persistent access while working.
- Put platform-wide information, such as server capabilities and backend readiness, on System. Use a confirmation dialog for deletion, with focus initially on Cancel. Return focus to the trigger or a surviving control when the trigger is removed.

### Inline collection previews

Use one row per card to preview related collections before opening them. The collection
label is a button that opens the complete collection. Each group then shows up to three
newest entries as interactive icons in the collection's own order. Give every overflowing
group its own visible + immediately after its last icon; never merge two groups behind one
control. A + names its collection and hidden count in its tooltip and accessible name, and
toggles only that group. Expanded lists stay independent: opening or closing one leaves the
others and the full collection in their prior state.

```
Results   [sheet][sheet][sheet][+]   [clip][clip][clip][+]
Sessions  [chat][chat]
```

Keep the displayed order meaningful. Previews follow the same order as the expanded
collection, except where a product rule prioritizes entries; for example Sessions places
waiting sessions first, then running ones, then the rest. When a group wraps in a narrow
panel, keep its + with its last icon rather than at the end of the row.

Every icon carries a native title with the same facts as its accessible name, including time,
status and available attribution. Sheet hints add a short summary excerpt or the outcome when
no summary exists. Paperclip hints identify the change, document and applicable selector.
Interactive icons are buttons or links with a visible keyboard focus ring, and unavailable
entries stay muted and disabled with their explanation. Omit the whole group when the server
omits its preview data instead of fabricating icons or totals.

Keep each label short. Show the collection name as the visible text and put its total in the
native title rather than a badge or a visible count. Prefer plain icon and label treatments
over pill or box chrome so the row reads as one line of related entries.

### Form actions

Place final actions in one bottom-right row at their natural widths. Start with a filled
primary action, then secondary actions, then a red outlined Delete or Archive. Pass Cancel,
Dismiss or Skip as the neutral opt-out. Use a 0.35rem gap between actions and 0.7rem before
the opt-out. Keep the 0.75rem distance from the field or content above independent.

For example, use `FormActions` with a primary Save, an outlined Delete and Cancel as
`optOut`. A create form with only Create and Cancel has the same opt-out gap. A lone Save
uses the same right alignment. Use `InlineActions` with compact secondary Add and Remove
buttons beside the list they edit. Set local actions to `type="button"`.

Use `ActionButton` with a familiar icon so the action can compact when its own container
narrows. Keep primary and opt-out actions directly reachable. Use the shared menu for
secondary overflow when compact actions still need more space. Give each button a
descriptive title and accessible name, with hover and keyboard focus hints for icons.

## List-and-detail layouts

- Use a list-and-detail layout when one tab manages many similar subjects: the list picks the subject and the remaining space shows its content. The System Backends tab is the model — a list of the configured backends (name with the id as fallback, enabled state, staged-change markers) on the left, the selected backend's settings in the rest. Integrations and Agents use the same shell with their own width preference and subject-specific tests.
- Make list entries navigation links so a selection is deep-linkable (`#/system/backends/<id>`), reloading restores it and browser Back walks selections. When nothing is selected, prompt for a selection instead of guessing one; when the route names an unknown subject, explain the miss and keep the list usable.
- Keep the list usable as it grows: scroll it inside its pane rather than the page, filter it client-side, and have clearing the filter restore every entry. Size the pane to its content by default, and let the separator between the panes be dragged or keyboard-adjusted (arrow keys; Home or a double-click restores the automatic width) with the choice remembered across visits. At narrow widths the list stacks above the detail so the existing keyboard flows keep working.
- Settings pages with multiple catalogs or workspace resources should use the shared list-and-detail layout. Give each page its own remembered list width, label each catalog group, retain a useful empty selection prompt, and keep unavailable selections and list failures local to the affected pane. List links must preserve browser history and reload selection; filtering must not discard the selected detail or an in-progress draft. At narrow widths, keep list selection and detail focus reachable in document order and hide the desktop resize separator.
- Put rarely changed fields in a collapsed section rather than hiding them elsewhere: use a disclosure that works with the keyboard and announces its state — a native `<details>`/`<summary>` as in the transcript blocks, or a button with `aria-expanded` and `aria-controls` as in the shell header. Keep the fields' existing rows and editors inside the section so nothing becomes uneditable.

## Visual review

- Run `just web-shots` to capture deterministic review screenshots into the git-ignored `web/screenshots/`. The fixtures include conversation, empty chat, System, the session panel with its Board and OpenSpec tabs at standard and narrow widths, OpenSpec change detail, Skills management, Projects list and detail, Agent selection and editing, and current attached Skills across blue, brown and sand palettes in both themes. The script fixes the browser clock, locale and time zone so the images are reproducible.
- Inspect the relevant light and dark screenshots after visual changes to check information placement, spacing, density and contrast at a glance.


## Conversation branches

Use **Send in new branch**, the fork arrow immediately to the right of **Send**,
to submit the draft directly into a branch. Send and Enter continue the
current session, including supported slash commands. The fork arrow submits
the original draft as literal text, including any leading slash.
Both buttons have equal square targets, distinct icons and hover/focus hints.
The complete question form uses **Submit answers** and, when branching is
available, **Submit answers in new branch**. Enter in an answer field submits to
the current request. Dismiss follows the submission buttons and can be used
with incomplete answers. After a successful fork, the new session opens and
the source remains available to answer independently.

When you delete a session with branches, the confirmation shows how many
sessions will be removed. If the subtree changes before deletion, open the
confirmation again to review the current count.

## Ideas runs

Keep the proposal limit beside the participant picker and show an unavailable
attachment beside its selector. While Ideas is running, put progress and Stop
together in the conversation. Keep the draft available and disable submission
until the run settles. Display ranked options in the order supplied by the
server. Show authors beside each option and preserve the distinction between
an unscored option and a score. Place original proposals in a disclosure when
options were grouped.

## Review runs

Show round and limit, phase, step counts, failures, current draft, threaded
comments and Stop together while Review runs; disable the composer until the
run settles. Offer Close only on open blocking threads of an active run whose
card location resolved, and keep the risk-acceptance explanation beside the
action. On a closure conflict, explain the change and refresh progress from the
session. Read result kind from the result data: render Review only when its
review object or kind is present, and keep absent-kind results as Ideas. Show
the final draft, failures, holder and rounds used, separating open
disagreements, accepted risks and other or resolved comments with author,
replies, decision actor and round attribution. Keep Review results readable
when only one result capability is advertised, and allow completed results to
be reused as project attachments.
