# Twiggy Genie

Order from a simulated food catalog through Genie chat or an MCP-capable client. FastAPI serves the browser UI, REST API, and MCP endpoint from one deployment. [Live Railway app](https://twiggy-genie-production-8be2be18.up.railway.app/)

## Try it

Choose **Try a demo** for a temporary vegetarian Bengaluru profile. The demo mints a fresh bearer, so each visitor gets a separate cart. To test email login, choose **Create an account**, enter your own test credentials, sign out from **Profile**, and sign back in. The app does not ship shared passwords.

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

Set `DATABASE_URL` in the local `.env`. In production, set it under Railway Variables. Set `GEMINI_API_KEY` to enable Gemini function calling. A missing key uses the guided engine. An optional `GEMINI_MODEL` overrides the default model alias. Keep credentials out of Git and chat.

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
.venv/bin/python scripts/eval_genie.py "$base" --output eval-result.json
```

The initial full guided-mode run against local PostgreSQL passed 34 of 40 intents with 0 observed constraint violations, 2.50 average MCP calls, 0.71 s average end-to-end latency, and $0 in model API charges. See [Phase 7](PHASE_7.md) for scoring and catalog limitations.

## Feature status

| Feature | Status |
| --- | --- |
| Auth, profiles, and eval tokens | Implemented |
| Catalog, cart, checkout, and simulator | Implemented |
| Eight bearer-authenticated MCP tools | Implemented |
| Tabbed mobile UI, chat, tool trace, approval, and order SSE | Implemented |
| Gemini search planning | Implemented. Requires a live API key to verify remote inference. |
| Memory, Hinglish, and voice | Outside this submission |

## AI usage log

Codex drafted implementation, documentation, tests, and deployment commands. It inspected the supplied brief and dataset, tested local PostgreSQL and the Railway API, and used MCP Inspector. The user created the GitHub and Railway projects, connected GitHub, and set the Neon database variable. The eval runner scores observed API outcomes. Guided-mode results are labeled separately from any Gemini run.

[Architecture](ARCHITECTURE.md) · [Submission checklist](SUBMISSION.md)
