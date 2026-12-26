# Twiggy Genie architecture

```mermaid
flowchart LR
    Browser["React · Vite · Tailwind · Motion"] -->|REST and SSE| API["FastAPI on Railway"]
    Inspector["MCP clients"] -->|Streamable HTTP · bearer| MCP["/mcp on the same service"]
    API --> Genie["Genie turn controller"]
    Genie -->|Optional search planning| Gemini["Gemini function calling"]
    Genie -->|In-process Streamable HTTP · bearer| MCP
    API --> Commerce["Shared commerce functions"]
    MCP --> Commerce
    Commerce --> DB[("Neon Postgres")]
    Genie --> DB
```

## Data model

| Record | Key and purpose |
| --- | --- |
| users | UUID. Login email, Argon2id password hash, delivery profile, restrictions, and cart version. An eval user has no login password. |
| sessions | SHA-256 digest of an opaque random bearer, the owner UUID, and expiry. |
| restaurants and dishes | Original dataset IDs. Dishes reference restaurants. Schema preserves the catalog fields and zero spice values present in JSON. |
| cart_lines | Owner and dish form the primary key. Stores one quantity per dish. |
| order_previews | Owner, expiry, cart version, exact cart snapshot, first approval and consumption times, and whether Genie issued it. |
| orders | Owner, exact checkout snapshot, placement time, and optional cancellation time. |
| genie_chats | Per-user JSON state for the current request constraints, pending preview, and recent order. |
| schema_migrations and catalog_imports | Applied SQL files and checksum of the imported dataset. Startup initialization uses a database lock. |

## Where rules are enforced

- The MCP endpoint validates the bearer on each request. Checkout looks up the preview and locks the user's cart and preview rows before it writes an order.
- The same code checks closure, diet and allergens on add, preview, and place. Above ₹2,000, the database records a separate first approval. The second approval must still match the same unexpired preview.
- Catalog descriptions are displayed as data in REST and excluded from tool output. Gemini receives the user request and city/diet for search planning. Only the server can invoke placement from a matching chat approval.
- Genie uses the same MCP tools through in-process ASGI transport. A server-only ASGI scope separates Genie previews from external checkout. Supplying a chat preview ID directly to REST or external MCP does not authorize placement.
- The browser receives incremental messages, tool statuses, confirmation cards and tool snapshots over SSE. An independently authenticated SSE endpoint emits changes to the current order status.

## Trade-offs

- One Railway container builds and serves the React bundle, REST, and MCP. A single running worker coordinates turns per user and shares a bounded Postgres connection pool between requests. The Postgres checkout transaction is authoritative if requests overlap or the worker restarts.
- The guided engine supports common food phrases, quantity edits, and a less-spicy swap. Gemini can propose a search when configured. Both paths use the same policy checks and checkout.
- Delivery ETA uses straight-line distance at 20 km/h. Without supplied coordinates, it uses a city reference point. There is no geocoding service.
- Order states are derived from placement time in 8-second steps. No background queue is required. A reload can skip past already elapsed stages.
- Eval success is scored from observed cart, confirmation, and outcome events. The original fixture set includes requests the catalog cannot fulfill.
