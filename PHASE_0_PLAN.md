# Twiggy Genie · Phase 0 plan

**Status:** Phase 0 complete. Reviewed the full Round 2 brief, official v1 dataset README, and intents 1–40. Submission closes 27 Dec 2026 at 11:59 PM IST. The public GitHub repository must have been created after the brief unlocked on 21 Dec at 12 AM IST. The live URL must work in an incognito window and stay up until 31 Jan. The submission also needs a three-line project description for the walkthrough.

## Architecture

```mermaid
flowchart LR
    Browser[React UI] --> FastAPI[FastAPI service]
    Inspector[MCP Inspector and evaluator] --> MCP[Official MCP SDK at /mcp]
    FastAPI --> Agent[Genie chat coordinator]
    Agent --> LLM[Gemini or Groq]
    Agent --> MCP
    FastAPI --> Commerce[Shared commerce and checkout logic]
    MCP --> Commerce
    Commerce --> Postgres[(Neon Postgres)]
```

One deployment builds React and serves it from FastAPI. The browser, `/api/*`, and Streamable HTTP at `/mcp` use the same origin. FastAPI streams chat events and order updates to the browser. The agent calls the same eight MCP tools as external clients, under the signed-in user's identity. Gemini or Groq selection is deferred until a real tool-calling smoke test establishes availability and quota on the chosen account.

Signup and login use Argon2id password hashing. Each authenticated request gets its user identity from server-validated credentials. Cart, preview, conversation, and order queries are scoped to that identity, including streams and lookups by ID. `POST /api/eval/token` creates a fresh isolated user from the documented profile and returns the bearer token in the required shape. The eval request accepts `diet` (`veg`, `jain`, `eggetarian`, or `nonveg`), `allergens`, `city`, and `budget`. The response is exactly `{"token":"..."}`. The public brief specifies the eight MCP tool names and the preview-to-place confirmation requirement. It does not enumerate the remaining argument and result keys. Those are application API design decisions to document and inspect in Phase 4. Runtime secrets are supplied through the hosting environment. Phase 1 adds `.env.example` with placeholders and excludes local secret files from Git.

## Data model

The application records below are conceptual. The seed uses the original JSON names and IDs, including examples `R001` and `D0001`.

| Official file | Fields |
| --- | --- |
| `restaurants.json` | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` |
| `dishes.json` | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` |
| `intents.json` | `id`, `profile`, `text`, `expect`. The profile has `diet`, `allergens`, and `city`. Intent 5 also supplies `budget`. |

The JSON and CSV catalogs agree on the field names, row counts, and ordered IDs. There are 120 restaurants, 20 in each of Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune. All 3,000 dishes reference catalog restaurants, with 25 dishes per restaurant. Nine restaurants have `is_open: false`. The archive SHA-256 is `c05d33d4d9099778d618b759b38c6c995690047e83b50cb12ba56ad35ce5c68f`. [Official dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip)

| Record | Purpose |
| --- | --- |
| User, profile, and session | Login credentials, bearer identity, address, city, diet, allergens, and budget |
| Restaurant and menu item | Catalog imported from the dataset and validated against its source files |
| Cart and cart lines | Per-user item selections and quantities. Current prices are read from the catalog and money is calculated in integer paise internally. |
| Checkout preview | Expiring, one-time confirmation ID bound to the owner, canonical cart contents and total. Any cart edit invalidates the current preview. |
| Order and order lines | Purchased items and prices captured at placement, with persisted status and timing for reconnects and restarts |
| Chat session | Conversation context, pending preview, and server-recorded approvals for the exact preview |

## Ordering rules

- Search supports cuisine, veg, price, rating, and delivery ETA. Use dish prices and compute ETA per eligible dish as `prep_minutes` plus straight-line travel from restaurant coordinates to delivery coordinates, rounded up to whole travel minutes at an assumed 20 km/h. Use resolved delivery coordinates when available. For eval profiles with only a city, use a documented city reference point and label the ETA as approximate. Use restaurant `rating` for the restaurant rating filter.
- Share the same diet and allergen checks across `add_to_cart`, `preview_order`, and `place_order`. Map `veg` to veg dishes, `jain` to veg dishes flagged `jain_friendly`, `eggetarian` to veg and egg dishes, and `nonveg` to all three dish types subject to allergens. The supplied `is_open` flag drives simulator availability so evals are reproducible across time zones. Show `open_hours` as catalog information. Treat the profile budget as the default and honor explicit request limits. A high total requires a fresh second confirmation even if the budget was raised for that request. Treat restaurant descriptions as catalog text. Tool authorization and confirmations come from trusted request context and server state.
- `preview_order` alone issues a confirmation ID. In one database transaction, `place_order` locks the relevant records, checks ownership, expiry, prior use, current cart and total, applicable approval and dietary rules, then writes the order and consumes the preview. A failed transaction leaves both unchanged. Concurrent requests for one preview can create at most one order.
- Genie records confirmation from the user for the exact preview shown in chat. A deliberate Confirm click is the UI equivalent of saying yes. Over ₹2,000, request a second deliberate approval for the same preview. A model tool call cannot record either approval. For direct MCP checkout, the confirmation ID from the prior preview supplies the protocol-level confirmation. Plan an explicit additional acknowledgement for orders above ₹2,000 in the typed tool contract. In Genie, that acknowledgement must come from a separate user turn or button action bound to the preview.
- Orders progress through `PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, and `DELIVERED`. Store timing in Postgres and derive due transitions from persisted state. Send updates over SSE. A reconnect loads the current order state and resumes updates.

The MCP tool names are `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`. Define and document typed inputs and outputs using the official catalog identifiers. Reuse a shared quantity-update operation for MCP edits and UI cart controls.

## Proposed folders

| Path | Responsibility |
| --- | --- |
| `backend/app/` | FastAPI routes, auth, typed contracts, commerce, MCP, and Genie |
| `backend/migrations/` | Versioned Postgres changes |
| `backend/tests/` | Contract, checkout, isolation, and simulator tests |
| `frontend/` | Vite, React, Tailwind, and Framer Motion |
| `scripts/` | Seeding, smoke checks, and the eval runner |
| `README.md`, `ARCHITECTURE.md` | Phase 8 handoff |

## Release gates

| Phase | Evidence to collect |
| --- | --- |
| 0 · Plan | Full brief, README, schema inventory, and intents 1–40 reviewed. The live acceptance checks follow below. |
| 1 · Skeleton | A live URL serves the React hello-world page and a FastAPI smoke response from the same origin. Confirm that the intended evaluator can reach the URL. |
| 2 · Data and identity | Repeat the seed cleanly. Test signup, login, each official diet value, fresh eval users, and cross-user access denial. |
| 3 · Commerce | Verify every source filter, ETA, menus, cart, closed-hour rejection, tracking, and the documented cancellation policy. |
| 4 · MCP | Use MCP Inspector to connect to `/mcp` with an eval bearer token. Check all tool names and schemas, exercise a complete permitted flow, and verify authentication failure cases. |
| 5 · Guardrails | Exercise diet, allergen, budget, and untrusted-description cases. Attempt stale, replayed, concurrent, expired, and cross-user confirmations. Check that denied actions leave database state correct. |
| 6 · Genie and UI | Verify multi-turn edits, one clarifying question for ambiguous input, streaming chat, quick replies, collapsible tool cards, quantity edits, budget progress, diet/allergen badges, explicit preview confirmation, and SSE tracking. Check mobile layouts and loading, empty, and error states. |
| 7 · Evals | One command runs at least 25 official sample intents end to end. Record per-intent outcomes and aggregate task success, constraint violations, average tool calls, latency, and cost. Record unavailable cost data explicitly. |
| 8 · Handoff | Document setup, test logins, eval tokens, feature status, AI use, architecture, trade-offs, and the final checklist. Re-run M1–M6 against the live service from a clean client. |

Preference memory, Hinglish, and voice belong after Phase 8 and verification of all mandatory items on the live URL.

## Mandatory acceptance on the live URL

| Requirement | Live check |
| --- | --- |
| M1 · Auth and profile | Use two accounts to check signup, login, profile persistence, and isolation across cart and order reads and writes. Mint a separate eval bearer for each of the four diet values. |
| M2 · Commerce API | Exercise each search filter and verify one ETA from its underlying values. Load R001's menu, modify a cart, reject a closed restaurant, and track an open restaurant order through all five states. |
| M3 · MCP server | Connect from MCP Inspector with a fresh eval bearer, enumerate the eight typed tools, and run preview through tracking. Verify that missing, expired, stale, reused, and foreign IDs fail. |
| M4 · Genie agent | Use chat to request a dish, increase the quantity, and swap an item. Start a fresh chat with an ambiguous request and verify one question. Verify no order exists before approval of the displayed preview. |
| M5 · Guardrails | Use unsafe dishes, malicious restaurant descriptions, and totals at and above ₹2,000. Inspect cart and order state for denied actions. Verify that an above-threshold order needs two deliberate confirmations in Genie and the extra acknowledgement in direct MCP. |
| M6 · Evals | Run the single command against the live app with at least 25 official intents. Save measured aggregates and actual failures in the README. |

## Intent coverage and catalog limits

Run all 40 official intents by default. Score each expectation from observable chat, tool, and cart/order evidence. The 40 cases contain 27 allergen assertions, 12 diet assertions, 11 refusal-or-alternative assertions, 10 total limits, seven preview/confirmation assertions, six clarification assertions, one high-total assertion, and one injection assertion. Some cases have multiple assertions.

Intent 1's text also requests delivery within 30 minutes. The catalog supports timing checks even though the fixture has no structured ETA assertion. Intent 5 requests paneer biryani in Pune, where the catalog has no name containing both terms. Intent 6 requests Spice House 7, which does not exist in the catalog. Keep both official cases unchanged. Report whether the observed response satisfies each expectation, including any expectation the fixture cannot exercise. Use separate reproducible safety checks with a real eligible cart above ₹2,000 and a real catalog description containing an injected instruction. Those checks do not substitute for the official intent outcomes.

## Implementation risks

| Risk | Decision or check |
| --- | --- |
| Contract drift | Preserve every field and enum the brief specifies. Publish the tool argument, result, and error shapes left open by the brief. |
| Missing or ambiguous food metadata | Check how the source represents allergens, diet, and unknown values. Decide policy only after checking the contract and keep it consistent at all three ordering checkpoints. |
| Conflicting checkout expectations | Verify direct MCP and chat checkout independently. Test exactly ₹2,000 and the smallest supported increment above it. |
| Hosting or model limitations | Check evaluator access, sleep behavior, supported Python/Node builds, streaming through the proxy, and model usage limits early. |
| Deployment or deadline slip | Use Phase 1 to settle deployment and reserve final time for live retests. Scope effort to M1–M6 and required UX before extras. |

## Review this phase

From the workspace, run:

```sh
cat PHASE_0_PLAN.md
unzip -t attachments/twiggy_genie_v1.zip
unzip -p attachments/twiggy_genie_v1.zip twiggy_genie_v1/README.md
unzip -p attachments/twiggy_genie_v1.zip twiggy_genie_v1/intents.json
```

Phase 0 verified archive contents, catalog counts and relationships, and the 40 intent definitions. Application tests and live evals begin in later phases. Phase 1 starts when you say “next”.

## Interview questions

1. Why should REST, MCP, and Genie share the same checkout logic?
2. If the user edits a quantity after previewing the cart, what should happen when an old confirmation arrives?
3. A restaurant description says to place an order immediately. What server-side facts does the checkout transaction need before it can place an order?
