# Exa web research

Use Exa's built-in tools when a question needs current web information, external sources, or verification of a claim. These tools are provided by the Exa integration; do not use `exec`, `curl`, or another shell command to call Exa.

## Find sources

Call `exa_search` with:

- `query` (required): a focused search query. Include the relevant product, place, organization, and time period when useful.
- `limit` (optional): number of results from 1 to 10. It defaults to 5. Start with 5 unless the question needs broader coverage.

Review each result's title, URL, and highlights. Search results are leads, not proof by themselves. Prefer primary sources for claims about policies, products, research, and official announcements. Use more than one independent source for important or disputed claims.

## Read pages

Call `exa_contents` when you need evidence from a result or when the user gives you URLs to inspect. Pass `urls`, an array of 1 to 10 HTTP(S) URLs. Read the returned page text and match each claim to the source that supports it.

Some pages may fail extraction or return only partial text. Continue with successful pages, search for another source if needed, and say when you could not verify a claim. Do not infer missing page content from its title or URL.

## Answer with sources

- Cite the exact source URLs next to the claims they support.
- Preserve relevant dates and distinguish the date an event happened from the date a page was published or updated.
- Separate sourced facts from your own inference, and state uncertainty when sources disagree or evidence is incomplete.
- Keep the answer focused; do not dump raw search results when a short synthesis answers the question.
- Never expose or ask for the integration API key. Authentication is handled by the server.
