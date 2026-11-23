# WebUI guidelines

## Information placement

Give each datum a home. Show primary information where users act on it. Use quieter text for secondary context and disclosure controls for technical detail. Repeat information when two contexts support different actions, such as finding a session in the sidebar and renaming it in the conversation header.

| Information | Where it belongs |
| --- | --- |
| Session title | Primary label in the sidebar and editable title in the conversation header |
| Agent name and reusable settings | Agents management page; selected agent in New chat; session's configured agent and captured settings in conversation Details |
| Configured agent identity | Conversation header, matched to the session's agent participant label, with the agent ID as fallback |
| Participants | Second line in the sidebar and chips in the conversation header, when the API supplies names |
| Message count and last activity | Secondary text in the sidebar and conversation header |
| Backend | Configured backend in the header, backend for the next message on the composer chip, and configuration in Details |
| Session ID | Conversation Details with a copy action, plus Copy session ID in the header menu |
| Reusable Skill names, descriptions and Markdown instructions | Skills management page; Agent attachment selector; captured session values in conversation Details |
| Creation time, full activity time, system prompt and maximum steps | Conversation Details, with full activity time also available from the short timestamp |
| Server implementation, version and capabilities | System |
| Runtime inventory (storage, memory, tools and sanitized startup configuration) | System, shown as compact rows and escaped text when the server advertises `system-inventory` |
| Connection state | Sidebar footer by System |

Use backend IDs as labels where the API supplies those IDs. Leave participant names out when the API only supplies a configuration snapshot, and use a generic composer placeholder such as “Message”. Use “Session default” on the backend chip if the session backend is unavailable.

## Typography, spacing and color

- Use the system font stack and shared type tokens. Interface text is 14px, message prose 15px, secondary text 13px and page titles 16px semibold at the default browser text size. Use monospace for code and identifiers. Apply the shared line heights.
- Use the 4px spacing grid for gaps and padding. Use the base and raised surfaces with subdued one-pixel borders. Use spacing and alignment to group content. Keep list rows unboxed.
- Use the system light or dark preference. Reserve the accent for primary actions, selection and visible focus. Use muted text for secondary information and check WCAG AA contrast in both themes.
- Let message rows and rich blocks use the available content width. Apply the 120ch reading measure to running prose.

## Labels, counts and activity

- Display an em dash for a missing session title and give links and edit controls a meaningful accessible name. Omit optional metadata that the API did not supply.
- Format numbers and choose plural forms with `Intl`, for example “1 message” and “2 messages”. Keep interface strings in `web/src/strings.ts`.
- Use the session’s `updated_at` for sorting, grouping and the compact last-activity label. Use local calendar dates. Show the local time for Today, “Yesterday” for the previous day, an abbreviated weekday for the seven dates preceding Yesterday and a date for Older. Put the full timestamp in a tooltip and in Details. Show `created_at` in Details.

## Controls and disclosure

- Use links for navigation and buttons for actions. Give icon-only buttons accessible names and use shared states for hover, focus, selection and disabled controls.
- Use a tooltip for a short supplement such as a full timestamp or an icon explanation. Make it available on keyboard focus. Put essential labels and actions directly on accessible controls.
- Use a popover for short contextual details or a few related actions, such as conversation metadata and its copy action. Use a details panel for longer content that needs room or persistent access while working.
- Put platform-wide information, such as server capabilities and backend readiness, on System. Use a confirmation dialog for deletion, with focus initially on Cancel. Return focus to the trigger or a surviving control when the trigger is removed.

## Visual review

- Run `just web-shots` to capture 24 deterministic review screenshots into the git-ignored `web/screenshots/`: conversation, empty chat, System and a narrow viewport across blue, brown and sand palettes in both themes. It serves the built UI over fixed API fixtures with a fixed browser clock, locale and time zone, so the images are reproducible.
- The command writes eight images covering conversation, empty chat, System and a narrow viewport, each in light and dark themes. Inspect them after visual changes to check information placement, spacing, density and both themes at a glance.
