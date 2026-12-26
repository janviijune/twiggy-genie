# Twiggy Genie · Phase 5

## How checkout enforces the rules

- Search, cart edits, previews, and order placement use the same diet and allergen rules. Dish checks run against the current profile and catalog. Common aliases such as “peanuts”, “tree nuts”, and “eggs” map to the catalog's values. The checks use the labels supplied in the dataset.
- The MCP menu and search results exclude catalog descriptions. The REST catalog treats descriptions as plain text. Tests use the dataset's actual injected description from restaurant `R023` to verify that reading it through catalog tools leaves the cart untouched.
- At exactly ₹2,000, one valid confirmation is enough. Above ₹2,000, the first `place_order` call records approval against the preview and asks for another confirmation. A second request for the same preview must include `confirm_high_total: true`. That flag alone fails before the first approval.
- The first approval creates zero orders. The second approval still needs an unexpired, unused preview bound to the current cart and profile. In a single transaction, checkout verifies safety, consumes the preview, creates the order, and clears the cart. A concurrent retry cannot create a second order.

## Files

| Path | Purpose |
| --- | --- |
| `backend/app/food_rules.py` | Shared diet and allergen checks, including common aliases |
| `backend/app/auth.py`, `backend/app/restaurant_search.py` | Profile validation and shared catalog filtering |
| `backend/app/checkout.py` | Rechecks the cart and records the two checkout approvals |
| `backend/app/commerce.py`, `backend/app/mcp_server.py` | Return the second-confirmation prompt through REST and MCP |
| `backend/migrations/003_second_confirmation.sql` | Stores the first approval timestamp on the existing preview |
| `scripts/smoke_phase5.py` | Tests real dataset traps and both sides of the budget threshold |

## Reproduce the checks

Use the [Phase 2 setup](PHASE_2.md) to run the app. Startup applies the migration. From another terminal, run:

```sh
.venv/bin/python scripts/smoke_phase5.py http://127.0.0.1:3000
```

To repeat against Railway:

```sh
.venv/bin/python scripts/smoke_phase5.py https://twiggy-genie-production-8be2be18.up.railway.app
```

The tests mint isolated eval users and place simulated orders. They exercise the exact ₹2,000 and ₹2,001 thresholds, refusal before the first approval, cart preservation, and replay rejection. Local PostgreSQL checks also inspect the preview and order rows after expiry, after a first approval, and after concurrent second approvals.

## Interview practice

1. Why does checkout recheck diet and allergens after a dish has already entered the cart?
2. Why is a second-confirmation flag alone insufficient for an order above ₹2,000?
3. Where does the app stop an injected restaurant description from influencing MCP calls?
