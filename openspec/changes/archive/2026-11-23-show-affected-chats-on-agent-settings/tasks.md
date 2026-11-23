# Tasks

## 1. Read and summarize affected chats

- [x] 1.1 Use the generated sessions client to fetch all pages for the selected agent with an abortable, agent-scoped query. Verify with mocked pages that the same filter is sent with each cursor, duplicate session IDs count once, and a legacy filter match carrying another durable agent ID is excluded.
- [x] 1.2 Compute the summary using a single rolling 24-hour cutoff per fetch. Verify with a fixed clock that the exact boundary is recent, the five newest titles follow API order, and overflow and earlier totals include matches from every page.

## 2. Show the summary above Save

- [x] 2.1 Add the edit-only summary above Save with shared styles and strings for the title list, untitled chats, counts and next-turn note. Extend the Agents component tests to verify placement, mixed and empty results, and absence from the create form.
- [x] 2.2 Add loading, unavailable and retry states. Verify that a page failure hides incomplete counts, retry reloads the summary, a late result for a different agent cannot appear, and valid settings can be saved during loading or after a summary failure.

## 3. Verify the integrated form

- [x] 3.1 Run `just web-test`, `just web-lint` and `just web-build`. Review the edit form with a representative mix of recent and older chats at desktop and narrow widths in light and dark themes.
