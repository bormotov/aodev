# Integrations

Integrations add server-side tools to selected agents. The initial catalog entry is Exa, which provides `exa_search` and `exa_contents`.

## Configure Exa

Sign in to the WebUI and open **System → Integrations**. Set the Exa endpoint (normally `https://api.exa.ai`), enter an Exa API key, and optionally write Markdown instructions in the editor. Save the settings. Instructions are stored as a managed Skill and remain editable in Skills. Clearing the editor detaches the Skill but keeps the record in Skills. The key is write-only: the page reports whether one is stored, but leaves the key field empty after reload. Enter a new value to replace it; use **Clear key** to remove it. Changing the endpoint's origin clears the stored key unless a replacement is entered in the same save.

Credentials are encrypted with a private key file beside the configured session database, named `<database>.integration-key`. Keep that file protected and back it up with the matching database. If it is lost, saved credentials cannot be recovered; clear and enter them again.

Create or edit an agent and select **Exa** under Integrations. The agent receives the integration's tools on its next turn. A connection that needs a key or whose encryption key is unavailable remains selected, but contributes no tools until configured.

## Add the sample Exa Skill

Copy the contents of [`skills/exa-research.md`](skills/exa-research.md) into the Markdown instructions editor in **System → Integrations** and save. The editor creates and links a managed Skill automatically. The Skill is loaded on demand by agents that select a ready Exa integration, and can also be edited from **Skills**.

Exa requests run from the server through the built-in `exa_search` and `exa_contents` tools; no shell or `curl` setup is needed. `exa_search` accepts `query` and an optional `limit` from 1 to 10 (default 5). `exa_contents` accepts 1 to 10 known HTTP(S) URLs. Results are bounded and provider failures use sanitized tool errors.
