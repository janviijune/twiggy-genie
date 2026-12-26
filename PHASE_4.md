# Twiggy Genie · Phase 4

The official MCP Python SDK serves Streamable HTTP at `/mcp` on the same deployment as the website and REST API. Each request verifies its bearer token using the existing session table. The tools resolve the user from that request and call the shared commerce functions. MCP tool outputs deliberately omit restaurant descriptions, which may contain injected instructions in this dataset.

The server uses stateless Streamable HTTP with JSON responses. Clients should send the bearer header on every request. Railway provides the public hostname automatically. For a custom deployment domain, set `MCP_PUBLIC_HOST` to the hostname without the scheme or path.

## Tools

| Tool | Input | Structured result |
| --- | --- | --- |
| `search_restaurants` | Optional `q`, `cuisine`, `veg`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice_level`, `open_only`, `limit` | Matching restaurants and eligible dishes |
| `get_menu` | `restaurant_id` | Catalog restaurant and menu |
| `add_to_cart` | `dish_id`, optional `quantity`, `replace`, and `remove_dish_id` | Updated cart. Adds one by default, replaces the quantity when `replace=true`, and removes a line when `quantity=0`. Set `remove_dish_id` for an atomic swap. |
| `view_cart` | No inputs | Current user's cart |
| `preview_order` | No inputs | Current cart snapshot and expiring confirmation ID |
| `place_order` | `confirmation_id`, optional `confirm_high_total` | Placed order. Above ₹2,000, first call without the extra flag and ask for another explicit approval before retrying with `confirm_high_total: true`. |
| `track_order` | `order_id` | Order snapshot and current status |
| `cancel_order` | `order_id` | Cancelled order, if still in the cancellation window |

## Test with MCP Inspector

With the Phase 2 setup running locally, use `base_url=http://127.0.0.1:3000`. The command below checks Railway. Use a fresh eval user for each test flow.

```bash
base_url=https://twiggy-genie-production-8be2be18.up.railway.app
eval_token=$(
  curl --fail --silent --show-error "$base_url/api/eval/token" \
    -H 'Content-Type: application/json' \
    --data '{"diet":"veg","allergens":["gluten"],"city":"Bengaluru","budget":500}' |
    python3 -c 'import json, sys; print(json.load(sys.stdin)["token"])'
)

npx --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base_url/mcp" \
  --transport http --header "Authorization: Bearer $eval_token" --method tools/list

npx --yes @modelcontextprotocol/inspector@2.20.0 --cli "$base_url/mcp" \
  --transport http --header "Authorization: Bearer $eval_token" --method tools/call \
  --tool-name get_menu --tool-arg restaurant_id=R001

unset eval_token
```

To exercise all eight tools, authentication errors, and checkout isolation:

```sh
.venv/bin/python scripts/smoke_phase4.py https://twiggy-genie-production-8be2be18.up.railway.app
```

## Files

| Path | Purpose |
| --- | --- |
| `backend/app/mcp_server.py` | MCP transport, bearer verification, typed schemas, and wrappers |
| `backend/app/main.py` | Registers the exact `/mcp` path and starts the SDK transport |
| `backend/app/database.py` | Shares connection and transaction handling across REST and MCP |
| `backend/app/checkout.py` | Supports atomic cart increments and quantity replacement |
| `backend/app/restaurant_search.py` | Shares restaurant metadata with an MCP result that excludes descriptions |
| `scripts/smoke_phase4.py` | Full Streamable HTTP smoke checks |
| `requirements.txt`, `.env.example` | Official SDK dependency and optional custom hostname |

## Interview practice

1. Why does the MCP server resolve the user from the bearer token on every request?
2. How does MCP reuse the REST checkout transaction?
3. What does the output schema tell a client that a prose response cannot?
