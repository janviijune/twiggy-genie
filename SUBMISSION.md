# Twiggy Genie · Submission checklist

## Links

- [Live app](https://twiggy-genie-production-8be2be18.up.railway.app/)
- [Public GitHub repository](https://github.com/janviijune/twiggy-genie)
- [REST documentation](https://twiggy-genie-production-8be2be18.up.railway.app/docs)
- [MCP endpoint](https://twiggy-genie-production-8be2be18.up.railway.app/mcp)

## Verified release

- Auth, profile isolation, commerce, MCP Inspector, and guardrail checks ran on Railway.
- Genie chat edits, preview approval, high-total approval, and delivery SSE passed the live smoke test.
- Browser checks passed at 1280 px and 375 px. The published site serves the same frontend bundles.
- The live eval ran all 40 official cases with 34 successes and zero observed constraint violations. Gemini function calling was exercised. [Results](eval-results.json)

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
