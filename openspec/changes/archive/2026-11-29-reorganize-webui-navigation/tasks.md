# Tasks

## 1. Primary navigation

- [x] 1.1 Reorder `Shell` links to Agents, Skills, Projects and remove the standalone Integrations link and prop. Update `Shell.test.tsx` to verify link order, Integrations absence, and availability filtering.

## 2. System Integrations tab and routing

- [x] 2.1 Embed the existing Integrations editor in `System`, preserving save, retry, and sign-in behavior. In `System.test.tsx` verify Backends → Integrations → Memory for capability-backed and configuration-only Memory, plus Integrations access without System configuration support. Run the existing editor tests against the embedded content.
- [x] 2.2 Route `#/integrations` to `#/system#integrations` with history replacement. Update `routes.test.ts` and `App.test.tsx` to verify direct open, reload, browser history, and default System fallback without an integrations request on unsupported servers.
- [x] 2.3 Update `docs/integrations.md` to point operators to System → Integrations. Verify the instructions for attaching Exa still point to the agent editor.

## 3. WebUI verification

- [x] 3.1 Run `pnpm test`, `pnpm lint`, and `pnpm build` from `web/` to check the navigation change across the WebUI.
