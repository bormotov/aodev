# Integrations

Integrations add server-side tools to selected agents. The catalog contains Exa, which provides `exa_search` and `exa_contents`, and Tavily, which provides `tavily_search`, `tavily_extract` and `tavily_research`. An agent can select one provider or both.

## Configure an integration

Sign in to the WebUI and open **System → Integrations**. Each entry has its own endpoint, API key and optional Markdown instructions. Exa's endpoint is normally `https://api.exa.ai` and Tavily's `https://api.tavily.com`. Enter the provider's API key, optionally write Markdown instructions in the editor, and save the settings. Instructions are stored as a managed Skill and remain editable in Skills. Clearing the editor detaches the Skill but keeps the record in Skills.

### API keys

The key is write-only: the page reports whether one is stored, but leaves the key field empty after reload. To rotate a key, enter the new value and save; it replaces the stored one. Use **Clear key** to remove it. Changing the endpoint's origin clears the stored key unless a replacement is entered in the same save. An entry without a usable key stays visible in the catalog and reports that it needs one.

Credentials are encrypted with a private key file beside the configured session database, named `<database>.integration-key`. Keep that file protected and back it up with the matching database. If it is lost, saved credentials cannot be recovered; clear and enter them again.

### Select integrations for an agent

Create or edit an agent and select **Exa**, **Tavily**, or both under Integrations. The agent receives the selected integrations' tools on its next turn. A connection that needs a key or whose encryption key is unavailable remains selected, but contributes no tools until configured.

## Exa tools

Exa requests run from the server through the built-in `exa_search` and `exa_contents` tools; no shell or `curl` setup is needed. `exa_search` accepts `query` and an optional `limit` from 1 to 10 (default 5). `exa_contents` accepts 1 to 10 known HTTP(S) URLs. Results are bounded and provider failures use sanitized tool errors.

## Tavily tools

Tavily requests run from the server through the built-in `tavily_search`, `tavily_extract` and `tavily_research` tools; no shell or `curl` setup is needed. Results are bounded and provider failures use sanitized tool errors.

- `tavily_search` accepts `query` (required, nonblank, at most 2,000 characters) and an optional integer `limit` from 1 to 10 (default 5). It returns up to the requested number of sources with their URLs, titles when available and bounded excerpts. An empty result list means Tavily found no matches.
- `tavily_extract` accepts `urls`, an array of 1 to 10 absolute HTTP(S) URLs of at most 2,048 characters each. Extraction can partly fail: readable pages arrive in `results` with bounded text, and URLs Tavily could not read arrive in `failed_results` with a safe message, so the agent can continue with the pages that worked.
- `tavily_research` accepts `input` (required, nonblank, at most 4,000 characters), a research question. The server submits one research task and waits for it inside the same tool call, polling until the provider finishes or five minutes pass. On completion the tool returns the report in `content` (capped at 20,000 characters, with `truncated` marking a shortened report) and up to 50 `sources` with URLs and titles when available. A failed task, an invalid response or an expired wait ends the call with a sanitized tool error, and the server never submits a replacement task on its own.

## Add a sample Skill

Copy the contents of a sample into the Markdown instructions editor in **System → Integrations** and save. The editor creates and links a managed Skill automatically. The Skill is loaded on demand by agents that select that ready integration, and can also be edited from **Skills**.

- Exa: [`skills/exa-research.md`](skills/exa-research.md)
- Tavily: [`skills/tavily-research.md`](skills/tavily-research.md)
