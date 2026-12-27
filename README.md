# Twiggy Genie

Order from a simulated food catalog through Genie chat or an MCP-capable client. FastAPI serves the browser UI, REST API, and MCP endpoint from one deployment. [Live Railway app](https://twiggy-genie-production-8be2be18.up.railway.app/)

## Try it and test sign-in

Choose **Try a demo** for a temporary vegetarian Bengaluru profile. The demo mints a fresh bearer, so each visitor gets a separate cart. To test email login, choose **Create an account**, enter your own test credentials, sign out from **Profile**, and sign back in. The app does not ship shared passwords.

The chat opens with **Suggested for you**, a selection of catalog dishes that fit your city, diet, allergens, and remaining budget. Try “I want something sweet,” then tap **More options** or say “without dairy” to keep refining the dessert search. Tap a dish to add it and review the cart. On the home menu, each restaurant has one card per dish name with a picker for its catalog versions. Each dish name has its own illustrative food photo.

You can also ask catalog questions without changing your cart. Try “Which of those is fastest?”, “And the allergens?”, or “Is Chaat Hub 1 open?” Genie reads the imported menus, prices, hours and tags. Gemini can interpret unfamiliar wording using the current catalog vocabulary and recent picks. The app looks up factual answers in the database and checks preferences again when you select a dish.

Say “any budget” to remove the cap from the current search, including after an empty result. Your saved budget, diet, and allergen preferences stay in place. If you ask for a cheaper or faster option and the list already contains the best match, Genie tells you the lowest available price or shortest estimated delivery.

Try “spicy and sweet,” then **Swap this dish** to change one course before selecting **Add both**. Genie checks the combined cart total and presents an order preview. You can declare allergies in chat, including several at once. They apply to suggestions and checkout until you say “clear chat allergies.” That command leaves profile allergies in place. Allergen tags cannot establish how a restaurant handles cross-contact. Genie holds back selectable recommendations when the catalog cannot verify a declared allergen.

Try “I’m allergic to milk” to see options worth checking, then **What should I ask the restaurant?** for a message you can copy. Ask “Which one should I go for?” to compare against the current picks. Gemini can also answer general cooking questions and write a conversational opening. Menu facts and allergy checks still come from the app. Genie keeps a short recent chat context to respond to follow-ups.

See [the pairing and allergy upgrade notes](GENIE_UPGRADE.md) for the intent audit, catalog limits, modified files, and validation commands.

Try “order a dosa,” then “make it two,” and confirm the updated preview. The tracker runs through five simulated delivery stages.

## Local setup

Use Python 3.12, Node 24, and Postgres.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
cp -n .env.example .env
```

Use [`.env.example`](.env.example) as the configuration template. Set `DATABASE_URL` in the local `.env`. In production, set it under Railway Variables. Set `GEMINI_API_KEY` to enable Gemini function calling. A missing key uses the guided engine. An optional `GEMINI_MODEL` overrides the default model alias. Keep credentials out of Git and chat.

```sh
.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 3000
```

The first startup migrates Postgres and imports the official checksummed dataset. See [Phase 2](PHASE_2.md) for manual seeding.

## MCP test token

Send the official profile to `POST /api/eval/token`. The response contains a bearer for a fresh isolated user.

```sh
curl --fail --silent --show-error \
  https://twiggy-genie-production-8be2be18.up.railway.app/api/eval/token \
  -H 'Content-Type: application/json' \
  --data '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

Use Streamable HTTP at `https://twiggy-genie-production-8be2be18.up.railway.app/mcp` and send `Authorization: Bearer <token>` on every request. See [Phase 4](PHASE_4.md) for the eight schemas and MCP Inspector instructions.

## Tests and evals

```sh
base=https://twiggy-genie-production-8be2be18.up.railway.app
.venv/bin/python scripts/smoke_phase2.py "$base"
.venv/bin/python scripts/smoke_phase3.py "$base"
.venv/bin/python scripts/smoke_phase4.py "$base"
.venv/bin/python scripts/smoke_phase5.py "$base"
.venv/bin/python scripts/smoke_phase6.py "$base"
.venv/bin/python scripts/smoke_suggestions.py "$base"
.venv/bin/python scripts/smoke_pairings.py "$base"
.venv/bin/python scripts/smoke_dialogue.py "$base" --gemini
.venv/bin/python scripts/eval_genie.py "$base" --output eval-result.json
```

### Verified Railway run

| Metric | Result |
| --- | --- |
| Task success | 34/40 |
| Observed constraint violations | 0 |
| Mean MCP tool calls | 2.75 per intent |
| Mean end-to-end latency | 14.32 seconds at concurrency 4 |
| Model cost | Unavailable. Provider billing was unavailable for this run. |

Gemini handled the search-planning step on 25 intents. 17 used a guided step, including approvals and clarifications, and 3 used the guided fallback after a provider failure. These counts can overlap. The six incomplete cases were 5, 6, 15, 20, 29, 34. [Per-intent results](eval-results.json) · [Scoring notes](PHASE_7.md)

## Feature status

| Feature | Status |
| --- | --- |
| Auth, profiles, and eval tokens | Implemented |
| Catalog, cart, checkout, and simulator | Implemented |
| Eight bearer-authenticated MCP tools | Implemented |
| Responsive UI, chat, tool trace, approval, and order SSE | Implemented |
| Recent chat context, pairing swaps, and chat-declared allergies | Implemented |
| Gemini search planning and conversational replies | Live. The Railway eval exercised Gemini function calling. |
| Hinglish and voice | Outside this submission |

## AI usage log

Codex drafted implementation, documentation, tests, and deployment commands. It inspected the supplied brief and dataset, tested local PostgreSQL, ran desktop and mobile browser checks, verified the Railway API, and used MCP Inspector. The user created the GitHub and Railway projects, connected GitHub, and set the Neon database variable. The food images were generated for the app. The eval runner scores observed API outcomes. The published report records Gemini, guided, and provider fallback per intent.

[Architecture](ARCHITECTURE.md) · [Submission checklist](SUBMISSION.md)
