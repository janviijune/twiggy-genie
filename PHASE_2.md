# Twiggy Genie · Phase 2

## How it works

- At startup, FastAPI checks for `DATABASE_URL`. If present, it applies new SQL migrations and imports the official v1 catalog on the first run. A database lock prevents two processes from running the importer together. The importer checks the official ZIP's SHA-256, uses the original JSON keys and IDs, and inserts or updates rows in one transaction.
- Signup hashes the password with Argon2id. Login verifies that hash. Both return an opaque bearer token valid for seven days. Postgres stores the token's digest and expiry. Profile routes get the account ID from the bearer token and use that ID in their SQL queries.
- `POST /api/eval/token` accepts the official four-field profile and creates a separate user and 24-hour token on every call. The eval profile has no address field. A regular signup requires an address. Use the bearer token as `Authorization: Bearer <token>`. MCP will reuse this same token lookup in Phase 4.

## Files

| Path | Purpose |
| --- | --- |
| `backend/migrations/001_initial.sql` | Users, sessions, restaurants, and dishes |
| `backend/app/catalog.py` | Migrations and checksummed, repeatable import |
| `backend/app/database.py` | Connection setup and per-request transaction |
| `backend/app/auth.py` | Signup, login, bearer lookup, profile, and eval token |
| `backend/app/main.py` | Startup initialization and API registration |
| `.env.example`, `requirements.txt` | Environment variables and dependencies |
| `scripts/smoke_phase2.py` | Repeatable signup, login, eval token, and isolation checks |

## Run locally

From the project root, create the Python environment if needed, build the frontend, and save a Postgres connection string in `.env`. The app loads that file automatically. Keep the connection string out of Git and chat.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm --prefix frontend ci
npm --prefix frontend run build
cp -n .env.example .env
```

After filling in `DATABASE_URL` in `.env`, run:

```sh
.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 3000
```

The app seeds on startup. For a manual import of the ZIP, use the path where you saved it:

```sh
.venv/bin/python -m backend.app.catalog --archive attachments/twiggy_genie_v1.zip
```

Omit `--archive` to let the importer download the official archive. Repeat the same command to verify that it upserts the existing catalog. In a Neon SQL editor, check the counts:

```sql
SELECT count(*) FROM restaurants;
SELECT count(*) FROM dishes;
```

Expect 120 restaurants and 3,000 dishes. The official JSON includes 430 dishes with `spice_level: 0`, despite the README listing 1–5. The importer keeps those values.

## API and smoke test

| Method and path | Input |
| --- | --- |
| `POST /api/auth/signup` | Eval profile fields, plus `email`, `password`, and `address` |
| `POST /api/auth/login` | `email` and `password` |
| `POST /api/eval/token` | `diet`, `allergens`, `city`, and `budget` |
| `GET /api/profile` | Bearer token |
| `PUT /api/profile` | Bearer token and the full profile, including `address` |

Open `/docs` on the running service to try the API. Run the script from a second terminal. It creates throwaway accounts.

```sh
.venv/bin/python scripts/smoke_phase2.py http://127.0.0.1:3000
```

To run the same smoke checks on Railway, change the argument to the public Railway origin.

Local verification used PostgreSQL 17. Startup import and two manual reseeds preserved all catalog rows and the original IDs. The HTTP smoke checks passed. Direct database checks also verified Argon2id hashes and rejection of an expired bearer token.

## Railway and Neon

In Neon, copy the PostgreSQL connection string. In Railway, open the Twiggy Genie service, add it as the `DATABASE_URL` variable, and deploy. The first startup with that variable applies the migration and seeds the catalog, so there is no manual upload step. Without that variable, the homepage and health endpoint stay available and the auth routes return 503. Once a valid variable is configured and deployment is complete, run the smoke command against the public domain.

## Interview practice

1. Why do passwords and bearer tokens use different kinds of hashing?
2. What keeps a repeated or concurrent catalog import from duplicating a dish?
3. How does the server keep a signed-in user from reading or updating someone else's profile?
