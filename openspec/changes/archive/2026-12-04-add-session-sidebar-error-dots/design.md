# Design

## Context

`web/src/features/sessions/Sessions.tsx` renders the three sidebar alerts from independent query states. In `web/src/app/Shell.tsx`, the System link uses the shared `StatusDot` to show API connection state. An individual sidebar request can fail or recover independently of that state.

## Goals / Non-Goals

Keep error presentation local to the sidebar and synchronize each dot with its existing alert. Connection monitoring and polling are outside this change.

## Decisions

- Render the shared error dot inside each existing alert using that alert's query state. This also marks server errors that produce the same notices while the API remains reachable. The existing project and plan availability checks continue to govern whether their alerts can render.
- Use the existing themed error color and dot sizing. Treat the dot as decorative inside the alert because the visible text already describes the failure. Keep the System link's accessible status label.
- Align the dot with the start of the message and let the text and Retry button wrap in the existing desktop sidebar and mobile drawer.

## Risks / Trade-offs

- The plan check has the longest message and can span multiple lines. Verify that the dot stays on the first line and Retry remains visible and operable at narrow widths.
- A shared connection flag can disagree with the result of an individual request. Using each alert's existing render condition keeps its dot and message synchronized during partial failure and recovery.
