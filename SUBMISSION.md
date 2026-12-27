# Twiggy Genie · Submission checklist

## Links

- [Live app](https://twiggy-genie-production-8be2be18.up.railway.app/)
- [Public GitHub repository](https://github.com/janviijune/twiggy-genie)
- [REST documentation](https://twiggy-genie-production-8be2be18.up.railway.app/docs)
- [MCP endpoint](https://twiggy-genie-production-8be2be18.up.railway.app/mcp)

## Pre-submission verification

- [x] **Public repository and creation date.** GitHub records creation on 25 Dec 2026 at 3:36 AM IST, after the 21 Dec midnight IST unlock.
- [x] **Secret scan.** Gitleaks found no leaks in the tracked release tree or the 22 commits leading to app release `8823860`. `.env` is ignored, and the tracked [`.env.example`](.env.example) contains placeholders.
- [x] **Fresh browser session.** The public Railway app loaded in isolated desktop and mobile browser contexts. **Try a demo**, a Genie message, and its follow-up worked without an existing account.
- [x] **README.** [README.md](README.md) covers setup, the environment template, credential-free demo and test sign-in, feature status, and AI use.
- [x] **Architecture.** [ARCHITECTURE.md](ARCHITECTURE.md) includes a Mermaid diagram, a data model, and design trade-offs.
- [x] **Required contract.** Live `POST /api/eval/token` minted fresh per-user bearers for `/mcp`. The published tool names matched the brief exactly: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.

## Verified release

- Auth, profile isolation, commerce, MCP Inspector, and guardrail checks ran on Railway.
- Genie chat edits, preview approval, high-total approval, and delivery SSE passed the live smoke test.
- Browser checks passed at 1280 px and 375 px. The published site serves the same frontend bundles.
- The published Railway eval recorded 34 successes across 40 official cases with zero observed constraint violations. Gemini function calling was exercised. [Results](eval-results.json)

## Submission steps

1. Open the live app from a clean browser session and try **Try a demo**.
2. Confirm signup and login, menu search, cart edits, preview approval, and delivery tracking.
3. Run the linked smoke scripts and the eval command from [README.md](README.md).
4. Keep the Railway app accessible through the period specified in the brief.
5. Submit the public GitHub URL and live Railway URL. Confirm the repository visibility, source notes, and AI usage log.

## Three-line description

```text
Twiggy Genie recommends dishes and pairings through conversational chat and supports ordering over eight MCP tools.
Gemini, FastAPI, React, and Neon combine catalog-backed recommendations with persistent allergy filters and explicit checkout approval.
I’d add restaurant-verified ingredient and cross-contact data next.
```

## Walkthrough practice

1. Where are the conditions that protect different users' carts?
2. How does the server know a high-total order received two approvals?
3. What did a catalog-limited eval failure teach you about measuring agent success?
