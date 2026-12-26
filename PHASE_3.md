# Twiggy Genie · Phase 3

## What changed

- Search filters restaurants by the signed-in user's city, cuisine, rating, and availability. The dish filters apply to the same eligible dish, including vegetarian status, price, ETA, and minimum spice. Search also respects the profile's diet and allergens.
- Menu and cart totals use the official catalog IDs and rupee prices. Setting a cart quantity replaces it. Zero removes the line. The same checks run when an item is added, when a preview is built, and when the order is placed.
- A preview issues a five-minute confirmation ID and records the cart version, line items, and total. Checkout locks the user's cart and preview in Postgres, checks the live cart and preview, consumes the ID, and creates the order in the same transaction. Orders above ₹2,000 require a first placement request followed by a separate `confirm_high_total` acknowledgement for the same preview. The later Genie flow will collect explicit user approval for the preview.
- The simulator calculates progress from a saved timestamp. Reloading the page or restarting the app keeps the same order timeline. Stages start at 0, 8, 16, 24, and 32 seconds. Users may cancel while an order is `PLACED` or `ACCEPTED`.

## ETA and catalog assumptions

- ETA is `prep_minutes + ceil(distance_km × 60 / 20)`. Distance is the great-circle distance from catalog restaurant coordinates to the saved delivery coordinates. The assumed travel speed is 20 km/h. Multi-item cart ETA uses the latest item ETA.
- Signup and profile update accept optional `delivery_lat` and `delivery_lng` together. Enter coordinates for the saved address if available. The service uses a city reference point and marks the estimate when coordinates are missing. The eval profile contract remains four fields.
- The dataset's `is_open` flag drives the simulator. `open_hours` remains catalog information. Search omits closed restaurants by default, and checkout rejects them even if the cart was created earlier.
- The profile budget is a default shown in the preview. Search supports a dish price cap. The extra checkout confirmation is triggered by the total going above ₹2,000.

## API routes

All routes below require `Authorization: Bearer <token>`. Open [Swagger UI](https://twiggy-genie-production-8be2be18.up.railway.app/docs) to see the JSON schemas.

| Method and path | Input |
| --- | --- |
| `GET /api/restaurants/search` | Query parameters `q`, `cuisine`, `veg`, `max_price`, `min_rating`, `max_eta_minutes`, `min_spice_level`, `open_only`, and `limit` |
| `GET /api/restaurants/{restaurant_id}/menu` | Restaurant ID, such as `R001` |
| `GET /api/cart` | Current user's cart |
| `PUT /api/cart/items/{dish_id}` | `{"quantity":2}`, for example |
| `POST /api/orders/preview` | Current cart |
| `POST /api/orders` | `{"confirmation_id":"..."}`. Above ₹2,000, send a separate request with `"confirm_high_total":true` after the second explicit approval. |
| `GET /api/orders/{order_id}` | Order ID |
| `POST /api/orders/{order_id}/cancel` | Order ID |

`max_price` is per dish in rupees. Omit `veg` to search for dishes allowed by the profile. Use `veg=true` to require vegetarian dishes and `veg=false` to require egg or non-vegetarian dishes, subject to the profile's restrictions.

## Files and tests

| Path | Purpose |
| --- | --- |
| `backend/migrations/002_commerce.sql` | Delivery coordinates, cart rows, previews, and orders |
| `backend/app/restaurant_search.py` | Catalog reads, typed result models, filters, and ETA |
| `backend/app/checkout.py` | Cart mutations, approval and order transactions, and simulator |
| `backend/app/commerce.py` | REST handlers that call the shared commerce functions |
| `backend/app/auth.py`, `backend/app/main.py` | Profile coordinates and commerce router registration |
| `scripts/smoke_phase3.py` | Public API smoke check with isolated throwaway eval users |

From the project root, start the app using the Phase 2 setup. Startup applies the new database migration. In a separate terminal, run:

```sh
.venv/bin/python scripts/smoke_phase2.py http://127.0.0.1:3000
.venv/bin/python scripts/smoke_phase3.py http://127.0.0.1:3000
```

For the Railway check, use the public origin:

```sh
python3 scripts/smoke_phase3.py https://twiggy-genie-production-8be2be18.up.railway.app
```

## Interview practice

1. Why must the price, spice, and ETA filters match the same dish?
2. What happens if two checkout requests try to use the same confirmation ID?
3. How does the simulator recover an order's current status after a server restart?
