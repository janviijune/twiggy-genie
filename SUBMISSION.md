# Twiggy Genie · Submission checklist

## Links

- [Live app](https://twiggy-genie-production-8be2be18.up.railway.app/)
- [Public GitHub repository](https://github.com/janviijune/twiggy-genie)
- [REST documentation](https://twiggy-genie-production-8be2be18.up.railway.app/docs)
- [MCP endpoint](https://twiggy-genie-production-8be2be18.up.railway.app/mcp)

## Final checks

1. Open the live app from a clean browser session and try **Try a demo**.
2. Confirm signup and login, menu search, cart edits, preview approval, and delivery tracking.
3. Run the linked smoke scripts and the eval command from [README.md](README.md).
4. Verify Gemini mode through a real chat ordering turn when the Railway key is configured. Verify the app remains accessible through the period specified in the brief.
5. Submit the public GitHub URL and live Railway URL. Confirm the repository visibility, source notes, and AI usage log.

## Three-line description

```text
Twiggy Genie lets you order from a food catalog through chat or eight MCP tools.
FastAPI, React, and Neon share transaction-backed diet, allergen, and checkout rules.
I’d expand the catalog and improve real-address ETA coverage next.
```

## Walkthrough practice

1. Where are the conditions that protect different users' carts?
2. How does the server know a high-total order received two approvals?
3. What did a catalog-limited eval failure teach you about measuring agent success?
