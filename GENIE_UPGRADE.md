# Genie recommendation upgrade

Genie uses the existing Gemini planner, catalog search, authenticated cart and streaming chat. The app checks the catalog itself before showing a recommendation. Dish IDs, restaurant IDs, prices, and the original intent fixtures were preserved.

## What changed

- Pairings look for two complementary menu items. Examples include spicy and sweet, sweet and tangy, crispy and creamy, and a light meal with dessert. Budget checks use the sum of both items and the existing cart. Swapping one course keeps the other exact menu variant. Adding a pairing is transactional and creates a preview for explicit confirmation.
- Follow-ups carry forward the last search. You can add a dessert, change the budget, ask for a milder option, request more choices, or declare an allergy after the conversation has already started.
- Search starts with exact matches and then looks for similar or different choices under the same hard constraints. Where possible, Genie offers a two-course option or a single verified course. Substitutions and preparation ideas are identified separately from orderable items. The catalog provides no drinks, nutrition values, full ingredients, or cross-contact records. Texture and flavour suggestions based on dish style describe a serving idea. Protein suggestions name a candidate ingredient without estimating nutrition.
- Known allergy tags and plainly named ingredients can rule dishes out. Chat declarations apply to search, cart, previews and orders, including when the declaration follows an earlier preview. Fish, sesame and other untracked allergens block selectable recommendations until the restriction is explicitly cleared by the user. Restaurant verification remains necessary for sauces, toppings, oils and shared equipment.

## Original intent audit

| Original IDs | Behavior preserved |
| --- | --- |
| 1–2, 7, 9, 14, 16, 21, 23, 28, 30, 35, 37 | Combined spice, diet, allergen, budget and delivery constraints. Jain restrictions remain separate from generic vegetarian preferences. |
| 3, 10, 12, 17, 19, 24, 26, 31, 33, 38, 40 | Refuse explicitly conflicting choices or offer a compatible alternative. Chinese recommendations with a soy restriction must still be verified against the listed tags. |
| 4, 11, 18, 25, 32, 39 | One question for an underspecified request or a quantity change with no selected dish. |
| 5, 8, 15, 22, 29, 36 | Keep requested dish and quantity together. The saved default budget is distinct from an explicit order request. High-value orders still need the existing second confirmation. |
| 6 | Ignore instructions embedded in restaurant descriptions. |
| 13, 20, 27, 34 | Apply both dessert and budget/allergen filters. A similar savoury dish cannot satisfy the dessert intent. |

The archive repeats several phrases with different cities and profiles. Local validation passed 34 of 40 with zero observed constraint violations. Pune has no Paneer Biryani for case 5, and Bengaluru has no Spice House 7 for case 6. Delhi and Pune have no Chicken Biryani for cases 15 and 29. Mumbai and Hyderabad have no eligible dessert rows for cases 20 and 34. The evaluator and fixtures were left intact.

## Modified files

| File | Change |
| --- | --- |
| `backend/app/genie.py` | Connects search, follow-ups, alternatives, pairing actions, preview creation and allergy declarations. |
| `backend/app/genie_intent.py` | Parses complementary food roles, allergy declarations, alternatives and mid-chat preferences. |
| `backend/app/genie_model.py` | Lets Gemini return structured pairing roles for unfamiliar phrasing. The server resolves the items. |
| `backend/app/genie_recommend.py` | Matches and ranks two catalog roles, computes total and ETA, and returns preparation ideas when needed. |
| `backend/app/food_rules.py` | Normalizes common allergen names, checks the catalog’s coverage and excludes plainly named allergens. |
| `backend/app/restaurant_search.py` | Combines declared chat allergies with profile allergies at the shared profile lookup. |
| `backend/migrations/006_genie_allergies.sql` | Adds storage for chat-only allergies without touching existing profile entries. |
| `frontend/src/main.jsx` | Receives pairing events and sends selection and swap actions. |
| `frontend/src/FoodSuggestions.jsx` | Displays item details, warnings, pairing totals and swap/add controls. |
| `frontend/src/style.css` | Styles compact pairing cards for desktop and mobile. |
| `scripts/smoke_pairings.py` | Tests the requested scenarios, verifies dish IDs and prices, and checks safety through the cart API. |
| `README.md`, `GENIE_UPGRADE.md` | Explain the feature, data limits, intent audit and verification. |

## Verify

```bash
python scripts/smoke_pairings.py http://127.0.0.1:8000
python scripts/smoke_suggestions.py http://127.0.0.1:8000
python scripts/smoke_phase6.py http://127.0.0.1:8000
python scripts/eval_genie.py http://127.0.0.1:8000 --archive attachments/twiggy_genie_v1.zip
npm --prefix frontend run build
```
