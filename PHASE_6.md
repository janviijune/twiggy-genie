# Phase 6 · Genie and frontend

Genie keeps an order preview on the server. A plain “yes” or the Confirm button can approve it. The button includes the exact preview ID and approval step. Cart changes and stale responses invalidate approval. A user must act again for an order above ₹2,000.

The React app includes signup, sign-in, a temporary demo profile, editable dietary preferences, quick replies, expandable tool cards, cart controls, a budget bar, confirmation cards, and a live order tracker. CSS adapts the layout for desktop and mobile. Motion respects the user's reduced-motion preference.

Important paths:

- `backend/app/genie.py` handles streaming turns, approval, and order events.
- `backend/app/genie_intent.py` interprets common ordering requests and preserves constraints.
- `backend/app/genie_model.py` connects Gemini's function calling to MCP search.
- `backend/migrations/004_genie_chat.sql` and `005_genie_preview_scope.sql` persist chat state and bind its previews.
- `frontend/src/main.jsx`, `Account.jsx`, `api.js`, and `style.css` implement the UI.
- `scripts/smoke_phase6.py` tests chat edits, approval isolation, and tracking.

```sh
.venv/bin/python scripts/smoke_phase6.py http://127.0.0.1:3000
```

1. Which server state connects the Confirm button to the exact cart?
2. Why does the model have search capability while placement stays in the turn controller?
3. How does the order tracker get updates after the first message?
