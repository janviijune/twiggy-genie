import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from dataclasses import asdict, replace
from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, StringConstraints
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse

from backend.app.auth import Connection, CurrentUser, bearer
from backend.app.checkout import preview_order as checkout_preview, set_quantity, track_order, view_cart
from backend.app.database import database_session
from backend.app.food_rules import ALLERGY_NOTE, untracked_allergens
from backend.app.genie_catalog import catalog_answer, catalog_names, catalog_terms, catalog_vocabulary, is_catalog_question, suggested_dish_answer
from backend.app.genie_dialogue import allergy_help, is_general_food_question, is_small_talk, safe_conversational_text
from backend.app.genie_intent import DESSERT_NAMES, Intent, allergy_declaration, item_matches, parse_intent, refine_suggestions, search_follow_up
from backend.app.genie_model import model_advice, model_opening, model_search
from backend.app.genie_recommend import ROLE_LABELS, dish_base, find_pairings, preparation_idea, protein_ingredient, role_match, role_reason
from backend.app.restaurant_search import SearchFilters, get_customer, search_restaurants, travel_minutes

router = APIRouter(prefix="/api")
locks = [asyncio.Lock() for _ in range(64)]
TERMINAL_STATES = {"DELIVERED", "CANCELLED"}
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
YES = re.compile(r"(?:yes(?: please)?|confirm(?: the order)?|place (?:the|my) order)[.! ]*$", re.I)
NO = re.compile(r"(?:no(?: thanks)?|do not order|decline|not now)[.! ]*$", re.I)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""
    action: Literal["message", "review", "confirm", "decline", "select_starter", "select_suggestion", "select_combo", "swap_combo"] = "message"
    dish_id: Annotated[str, StringConstraints(pattern=r"^D[0-9]{4}$")] | None = None
    combo_id: Annotated[str, StringConstraints(pattern=r"^D[0-9]{4}:D[0-9]{4}$")] | None = None
    slot: Literal[0, 1] | None = None
    confirmation_id: UUID | None = None
    approval_step: Literal[1, 2] | None = None


class Suggestion(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    restaurant_name: str
    cuisine: str
    price: int
    eta_minutes: int
    category: str = ""
    description: str = ""
    reason: str = ""
    warning: str = ""


class SuggestionList(BaseModel):
    items: list[Suggestion]


class ToolFailure(Exception):
    pass


def read_state(user_id: UUID) -> dict:
    with database_session() as database:
        row = database.execute(
            "SELECT state FROM genie_chats WHERE user_id=%s", (user_id,)
        ).fetchone()
        return row["state"] if row else {}


def save_state(user_id: UUID, state: dict) -> None:
    with database_session() as database:
        database.execute(
            """INSERT INTO genie_chats (user_id, state) VALUES (%s, %s)
               ON CONFLICT (user_id) DO UPDATE SET state=EXCLUDED.state""",
            (user_id, Jsonb(state)),
        )


def chat_profile(user_id: UUID) -> dict:
    with database_session() as database:
        return get_customer(database, user_id)


def update_genie_allergies(user_id: UUID, names: list[str], *, clear=False) -> dict:
    with database_session() as database:
        current = get_customer(database, user_id, lock=True)["genie_allergies"]
        updated = [] if clear else sorted(set(current) | set(names))
        if updated != current:
            database.execute("UPDATE users SET genie_allergies=%s, cart_version=cart_version+1 WHERE id=%s", (updated, user_id))
        return get_customer(database, user_id)


def add_combo(user_id: UUID, combo: dict, intent: Intent) -> dict:
    with database_session() as database:
        customer = get_customer(database, user_id, lock=True)
        for item in combo["items"]:
            row = database.execute(
                "SELECT d.*, r.city, r.is_open, r.lat, r.lng FROM dishes d "
                "JOIN restaurants r ON r.id=d.restaurant_id WHERE d.id=%s FOR SHARE OF d, r", (item["dish_id"],),
            ).fetchone()
            if (not row or row["city"] != customer["city"] or row["price"] != item["price"]
                    or not item_matches(row, replace(intent, dessert=False), customer)
                    or intent.eta is not None and travel_minutes(row, customer) + row["prep_minutes"] > intent.eta):
                raise HTTPException(409, "This pairing changed. Ask Genie to refresh the options.")
            set_quantity(database, user_id, item["dish_id"], intent.quantity, increment=True)
        preview = checkout_preview(database, user_id, genie=True)
        if intent.total is not None and preview.cart.total > intent.total:
            raise HTTPException(409, "Your cart changed and this pairing would exceed the budget. Ask for a fresh pairing.")
        return preview.model_dump(mode="json")

def packet(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def record_reply_usage(metrics: dict, usage: dict):
    metrics["model"] = usage["model"]
    for field in ("input_tokens", "output_tokens", "estimated_cost_usd"):
        before, extra = metrics.get(field, 0), usage[field]
        metrics[field] = None if before is None or extra is None else before + extra


@asynccontextmanager
async def tool_session(app, token):
    # The same Streamable HTTP endpoint, in process. The HTTP bearer is still verified.
    async def internal_app(scope, receive, send):
        scope.setdefault("state", {})["genie_internal"] = True
        await app(scope, receive, send)

    transport = httpx.ASGITransport(app=internal_app)
    async with httpx.AsyncClient(
        transport=transport, headers={"Authorization": f"Bearer {token}"}, timeout=20,
    ) as client:
        async with streamable_http_client(
            "http://localhost/mcp", http_client=client, terminate_on_close=False,
        ) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                yield session


def preview_active(preview: dict | None) -> bool:
    return bool(preview and datetime.fromisoformat(preview["expires_at"]) > datetime.now(timezone.utc))


def track_snapshot(user_id: UUID, order_id: UUID) -> dict:
    with database_session() as database:
        return track_order(database, user_id, order_id).model_dump(mode="json")


def choices_from(search: dict, intent, profile: dict, cart: dict) -> list[tuple[dict, dict]]:
    choices = []
    for result in search["restaurants"]:
        restaurant = result["restaurant"]
        if intent.restaurant and intent.restaurant.casefold() != restaurant["name"].casefold():
            continue
        for dish in result["dishes"]:
            if not item_matches(dish, intent, profile):
                continue
            if intent.query and not all(word in dish["name"].casefold() for word in intent.query.split()):
                continue
            remaining = intent.total if intent.total is not None else None
            if remaining is not None and cart["total"] + dish["price"] * intent.quantity > remaining:
                continue
            choices.append((dish, restaurant))
    if intent.light:
        return sorted(choices, key=lambda pair: (pair[0]["spice_level"], pair[0]["price"]))
    if intent.spice:
        return sorted(choices, key=lambda pair: (-pair[0]["spice_level"], pair[0]["eta_minutes"]))
    return sorted(choices, key=lambda pair: (pair[0]["price"], -pair[0]["rating"], pair[0]["eta_minutes"]))


def suggestion_card(dish: dict, restaurant: dict, *, role="", allergy=False) -> Suggestion:
    diet = "Jain-friendly" if dish["jain_friendly"] else {"veg": "Vegetarian", "egg": "Contains egg", "nonveg": "Non-vegetarian"}[dish["veg_type"]]
    return Suggestion(
        dish_id=dish["id"], name=dish["name"],
        restaurant_id=restaurant["id"], restaurant_name=restaurant["name"],
        cuisine=restaurant["cuisine"], price=dish["price"], eta_minutes=dish["eta_minutes"],
        category=ROLE_LABELS[role] if role else restaurant["cuisine"],
        description=f"{diet} · {restaurant['cuisine']}",
        reason=role_reason(dish, role) if role else f"Listed heat level {dish['spice_level']}/5.",
        warning=("Listed allergens: " + ", ".join(dish["allergens"])) if dish["allergens"] else
                ("No allergen tags listed. Verification is needed." if allergy else ""),
    )


def suggestion_cards(choices: list[tuple[dict, dict]], *, prefer_variety=True) -> list[Suggestion]:
    cards = []
    names = set()
    cuisines = set()
    for unique_cuisine in ((True, False) if prefer_variety else (False,)):
        for dish, restaurant in choices:
            name = dish["name"].split(" (", maxsplit=1)[0].casefold()
            cuisine = restaurant["cuisine"]
            if name in names or (unique_cuisine and cuisine in cuisines):
                continue
            cards.append(suggestion_card(dish, restaurant))
            names.add(name)
            cuisines.add(cuisine)
            if len(cards) == 3:
                return cards
    return cards


def starter_choices(result: dict, customer: dict, cart: dict) -> list[Suggestion]:
    intent = Intent(total=int(customer["budget"]))
    choices = choices_from(result, intent, customer, cart)
    choices.sort(key=lambda pair: (pair[0]["eta_minutes"], -pair[0]["rating"], pair[0]["price"]))
    return suggestion_cards(choices)


async def cart_matches_request(cart: dict, intent: Intent, profile: dict, call) -> bool:
    if not (intent.diet or intent.allergens or intent.eta is not None):
        return True
    menus = {}
    for item in cart["items"]:
        restaurant_id = item["restaurant_id"]
        if restaurant_id not in menus:
            menus[restaurant_id] = await call("get_menu", {"restaurant_id": restaurant_id})
        current = next(dish for dish in menus[restaurant_id]["dishes"] if dish["id"] == item["dish_id"])
        if (not item_matches(current, intent, profile)
                or intent.eta is not None and current["eta_minutes"] > intent.eta):
            return False
    return True


async def assistant_turn(turn: Turn, state: dict, profile: dict, call, emit, persist, metrics, user_id: UUID) -> str:
    text = turn.text.strip()
    pending = state.get("pending")
    action = turn.action
    if action == "message" and YES.fullmatch(text):
        action = "confirm"
    if action == "message" and NO.fullmatch(text):
        action = "decline"

    def clear_preview():
        state.pop("pending", None)
        emit("preview_cleared", {})

    note = ""
    declared = []
    if action == "message":
        if re.fullmatch(r"clear (?:my )?chat allergies[.!? ]*", text, re.I):
            await run_in_threadpool(update_genie_allergies, user_id, [], clear=True)
            clear_preview()
            state.pop("combinations", None)
            state.pop("suggestions", None)
            return "I cleared the allergies you declared in chat. Your profile allergies still apply."
        declared, remaining_text = allergy_declaration(text)
        if declared:
            profile = await run_in_threadpool(update_genie_allergies, user_id, declared)
            clear_preview()
            state.pop("suggestions", None)
            state.pop("combinations", None)
            names = ", ".join("milk and dairy" if name == "dairy" else name.replace("_", " ") for name in declared)
            note = f"Thanks for telling me. I’ve saved {names} as something to avoid. "
            text = remaining_text

    async def pair_options(intent, cart, result, *, fixed=None, slot=None, wanted="", exclude=(), rank=""):
        relaxed = replace(intent, query="", dessert=False, spice=None)
        choices = choices_from(result, relaxed, profile, cart)
        pairs = find_pairings(choices, intent, None if intent.total is None else intent.total - cart["total"],
                              fixed=fixed, replace_slot=slot, wanted=wanted, exclude=exclude, rank=rank)
        if not pairs:
            return None
        rank_note = ""
        earlier = state.get("combinations", {}).get("items", [])
        if rank in {"cheaper", "faster"} and earlier:
            field, index = ("total", 3) if rank == "cheaper" else ("eta_minutes", 4)
            best = pairs[0][index]
            threshold = min(item[field] for item in earlier)
            if best >= threshold:
                pairs = [pair for pair in pairs if pair[index] == best]
                rank_note = (f"₹{best:,} is the lowest pairing price I found. " if rank == "cheaper"
                             else f"About {best} minutes is the fastest pairing estimate I found. ")
            else:
                pairs = [pair for pair in pairs if pair[index] < threshold]
        combos = [{"combo_id": key, "items": [suggestion_card(dish, restaurant, role=role, allergy=bool(profile["allergens"])).model_dump()
                                             for (dish, restaurant), role in zip((left, right), intent.pairing)],
                   "total": total, "eta_minutes": eta, "quantity": intent.quantity}
                  for key, left, right, total, eta in pairs]
        state["combinations"] = {"items": combos, "intent": asdict(intent), "exclude": sorted(exclude)}
        state["search_context"] = asdict(intent)
        state.pop("suggestions", None)
        state.pop("catalog_topic", None)
        emit("combinations", {"items": combos, "warning": ALLERGY_NOTE if profile["allergens"] else ""})
        emit("replies", {"items": ["More options", "Something cheaper", "Something faster"]})
        first, second = combos[0]["items"]
        intro = "I kept the other dish and found these replacements." if fixed else "Here’s a pairing that brings those cravings together."
        return f"{note}{rank_note}{intro} Try {first['name']} with {second['name']} for ₹{combos[0]['total']:,}. " + (ALLERGY_NOTE if profile["allergens"] else "You can swap either item before adding both.")

    async def interpret(context):
        try:
            catalog = await run_in_threadpool(catalog_vocabulary, profile["city"])
            args, usage = await model_search(text, profile["city"], profile["diet"], catalog=catalog,
                                             context={**context, "recent_turns": state.get("recent_turns", [])})
            metrics.update(mode="gemini", **usage)
            return args
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
            metrics.update(mode="guided_fallback", estimated_cost_usd=None)
            return {}

    async def preview() -> str:
        result = await call("preview_order")
        pending_preview = {**result, "approval_step": 1}
        state["pending"] = pending_preview
        await persist()
        emit("preview", pending_preview)
        return f"Your cart totals ₹{result['cart']['total']:,}. Would you like to confirm this preview?"

    if action == "decline":
        state.pop("pending", None)
        emit("preview_cleared", {})
        return "Okay. Your cart is available if you want to make changes."

    combo_state = state.get("combinations", {})
    requested_swap = re.search(r"\b(?:swap|replace|change) (?:the |my )?(dessert|main|snack|starter|first|second)(?: (?:with|for) (.+))?", text, re.I)
    if action in {"select_combo", "swap_combo"} or action == "message" and requested_swap and combo_state.get("items"):
        combos = combo_state.get("items", [])
        combo = next((item for item in combos if item["combo_id"] == turn.combo_id), None) if turn.combo_id else next(iter(combos), None)
        if not combo or "intent" not in combo_state:
            return "That pairing was updated. Ask for fresh options to use your current preferences."
        intent = Intent(**combo_state["intent"])
        if action == "select_combo":
            if turn.combo_id is None:
                return "Choose a pairing card to add its two dishes."
            try:
                result = await run_in_threadpool(add_combo, user_id, combo, intent)
            except HTTPException as error:
                return str(error.detail)
            state["pending"] = {**result, "approval_step": 1}
            state["limit"] = intent.total
            state.pop("combinations", None)
            await persist()
            emit("cart", result["cart"])
            emit("preview", state["pending"])
            return f"Both dishes are in your cart. Review the ₹{result['cart']['total']:,} preview before confirming."
        slot = turn.slot
        wanted = ""
        if requested_swap:
            role = {"starter": "snack"}.get(requested_swap[1].lower(), requested_swap[1].lower())
            slot = 0 if role == "first" else 1 if role == "second" else 0 if role == "main" else next((i for i, value in enumerate(intent.pairing) if value == role), None)
            wanted = (requested_swap[2] or "").strip(" .!?").casefold()
        if slot is None:
            return "Which part of the pairing would you like to swap?"
        if intent.pairing[slot] == "named":
            roles = list(intent.pairing)
            roles[slot] = "dessert" if dish_base(combo["items"][slot]["name"]) in DESSERT_NAMES else "main"
            intent = replace(intent, pairing=tuple(roles))
        cart = await call("view_cart")
        result = await call("search_restaurants", {"limit": 30})
        message = await pair_options(intent, cart, result, fixed=combo["items"], slot=slot, wanted=wanted)
        return message or "I can keep the other dish. This swap has no verified match within your current budget and preferences. Try another item or set a new budget."

    if action == "confirm":
        if not preview_active(pending):
            state.pop("pending", None)
            emit("preview_cleared", {})
            return "This preview is no longer active. Review your cart to get a fresh one."
        if (turn.confirmation_id and str(turn.confirmation_id) != pending["confirmation_id"]
                or turn.approval_step is not None and turn.approval_step != pending["approval_step"]
                or turn.action == "confirm" and (turn.confirmation_id is None or turn.approval_step is None)):
            return "That approval does not match the preview. Please confirm the one shown."
        args = {"confirmation_id": pending["confirmation_id"]}
        if pending["approval_step"] == 2:
            args["confirm_high_total"] = True
        state.pop("pending", None)
        await persist()
        try:
            order = await call("place_order", args)
        except ToolFailure as error:
            if pending["approval_step"] == 1 and pending["requires_second_confirmation"] and "confirm again" in str(error):
                pending = {**pending, "approval_step": 2}
                state["pending"] = pending
                await persist()
                emit("preview", pending)
                return f"This order is ₹{pending['cart']['total']:,}. Please confirm a second time."
            emit("preview_cleared", {})
            raise
        state.pop("limit", None)
        state.pop("last_request", None)
        state.pop("last_intent", None)
        state.pop("search_context", None)
        state["order"] = order
        emit("preview_cleared", {})
        emit("order", order)
        await persist()
        return "Order placed. You can follow its progress in the tracker."

    if action == "message" and re.fullmatch(r"(?:what can you do|how can you help|help)[?!. ]*", text, re.I):
        emit("replies", {"items": ["What’s good?", "What cuisines are available?", "Which cities do you cover?"]})
        return "I can look up dishes, prices, restaurant hours and allergen tags, or find something that fits your taste and budget. What would you like to try?"
    if action == "message" and re.fullmatch(r"(?:thanks|thank you|thanks genie)[!. ]*", text, re.I):
        return "You’re welcome!"
    if action == "message":
        help_message = allergy_help(text, profile["allergens"])
        if help_message:
            emit("replies", {"items": ["Suggest some dishes", "Something spicy", "Find a light meal"]})
            return note + help_message
        if is_small_talk(text) or is_general_food_question(text):
            if os.getenv("GEMINI_API_KEY"):
                try:
                    reply, usage = await model_advice(text, state.get("recent_turns", []), profile["allergens"])
                    record_reply_usage(metrics, usage)
                    if safe_conversational_text(reply, allergies=profile["allergens"]):
                        metrics["reply_mode"] = "gemini"
                        return reply
                    metrics["reply_mode"] = "guided_fallback"
                except (httpx.HTTPError, ValueError, KeyError, IndexError, AttributeError, TypeError):
                    metrics.update(reply_mode="guided_fallback", estimated_cost_usd=None)
            if is_small_talk(text):
                emit("replies", {"items": ["What’s good?", "Suggest a spicy and sweet pairing"]})
                return "I’m Genie, your food companion. What kind of meal are you in the mood for today?"
    saved = state.get("suggestions", {})
    shown = saved.get("items", [])
    search_context = state.get("search_context", saved.get("intent"))
    topic = state.get("catalog_topic", {})
    if action == "message" and shown:
        answer = await run_in_threadpool(suggested_dish_answer, text, profile, shown, topic)
        if answer:
            message, state["catalog_topic"] = answer
            return message
    if action == "message" and is_catalog_question(text):
        answer, new_topic = await run_in_threadpool(catalog_answer, text, profile, topic)
        if answer.startswith("Which dish or restaurant") and os.getenv("GEMINI_API_KEY"):
            plan = await interpret({"search": search_context, "topic": topic})
            if plan.get("question") or plan.get("q"):
                answer, new_topic = await run_in_threadpool(
                    catalog_answer, plan.get("question") or text, profile, topic, plan.get("q", ""),
                )
        state["catalog_topic"] = new_topic
        return answer

    if action in {"select_starter", "select_suggestion"}:
        clear_preview()
        cart = await call("view_cart")
        if action == "select_starter":
            result = await call("search_restaurants", {"limit": 30})
            cards = [card.model_dump() for card in starter_choices(result, profile, cart)]
            intent = Intent(total=int(profile["budget"]))
            request_text = ""
        else:
            saved = state.get("suggestions", {})
            cards = saved.get("items", [])
            request_text = saved.get("request", "")
            intent = Intent(**saved["intent"]) if "intent" in saved else parse_intent(request_text, profile)
            if intent.total is None and not intent.any_budget:
                intent.total = int(profile["budget"])
        selected = next((card for card in cards if card["dish_id"] == turn.dish_id), None)
        if not selected:
            return "That suggestion is no longer in this list. Ask for fresh suggestions."
        menu = await call("get_menu", {"restaurant_id": selected["restaurant_id"]})
        dish = next((item for item in menu["dishes"] if item["id"] == turn.dish_id), None)
        if (not dish or not menu["restaurant"]["is_open"]
                or menu["restaurant"]["city"] != profile["city"]
                or not item_matches(dish, intent, profile)
                or intent.eta is not None and dish["eta_minutes"] > intent.eta
                or intent.spice is not None and dish["spice_level"] < intent.spice
                or intent.total is not None and cart["total"] + dish["price"] * intent.quantity > intent.total):
            return "That dish no longer fits your preferences or remaining budget. Ask for fresh suggestions."
        if not await cart_matches_request(cart, intent, profile, call):
            return "An item already in your cart conflicts with this request. Would you like to remove it?"
        await call("add_to_cart", {"dish_id": selected["dish_id"], "quantity": intent.quantity})
        emit("dish_added", {"item": suggestion_card(dish, menu["restaurant"]).model_dump(),
                            "quantity": intent.quantity})
        state["last_request"] = request_text
        state["last_intent"] = asdict(intent)
        state["limit"] = intent.total
        state.pop("suggestions", None)
        message = await preview()
        return f"I added {intent.quantity} × {selected['name']}. {message}"

    if action == "review" or re.search(r"\b(preview|review|checkout|check out)\b", text, re.I):
        clear_preview()
        cart = await call("view_cart")
        if not cart["items"]:
            return "Your cart is empty. What would you like to eat?"
        if state.get("limit") is not None and cart["total"] > state["limit"]:
            return f"Your cart is above the ₹{state['limit']} limit you gave me. Reduce the quantity or tell me a new budget."
        return await preview()
    if re.fullmatch(r"(?i)(show |view )?(my |the )?cart[.!]?", text):
        cart = await call("view_cart")
        return f"Your cart totals ₹{cart['total']:,}." if cart["items"] else "Your cart is empty."

    order = state.get("order")
    if re.search(r"\b(track|cancel)\b", text, re.I) and re.search(r"\border\b", text, re.I):
        if not order:
            return "There’s no order in this conversation yet."
        cancel = "cancel" in text.casefold()
        order = await call("cancel_order" if cancel else "track_order", {"order_id": order["order_id"]})
        state["order"] = order
        emit("order", order)
        return f"Your order is {order['status'].replace('_', ' ').lower()}."

    if re.fullmatch(r"(?:hi|hey|hello|hey genie|hello genie)[!. ]*", text, re.I):
        emit("replies", {"items": ["What’s good?", "I’m craving something spicy", "Suggest a dessert"]})
        return "Hey! Tell me what you’re craving. I can find something spicy, quick, or within your budget."

    previous = Intent(**search_context) if search_context else None
    follow_up = search_follow_up(text)
    if follow_up and not previous:
        emit("outcome", {"kind": "clarify"})
        return "What dish or kind of food should I look for?"
    refined = refine_suggestions(text, previous) if previous else None
    intent = refined or parse_intent(text, profile)
    if declared and (not text or re.fullmatch(r"(?:what (?:can|should) i (?:eat|order)|(?:give me )?suggestions)[?! ]*", text)):
        intent = replace(previous, browse=True) if previous else Intent(browse=True)
        refined = intent
    elif previous and re.match(r"^(?:but )?(?:i )?(?:also|too|and)\b", text, re.I) and intent.dessert and previous.spice:
        intent = replace(previous, pairing=("spicy", "dessert"), dessert=True, browse=True,
                         total=intent.total if intent.total is not None else previous.total)
        refined = intent
    untracked = untracked_allergens([*profile["allergens"], *intent.allergens])
    if untracked:
        return (note + f"The menu doesn’t track {', '.join(sorted(untracked))} consistently. "
                + preparation_idea(intent, profile["allergens"]) + " " + ALLERGY_NOTE + " "
                "I’ll hold back selectable dishes until the restaurant can verify those details.")
    if intent.unsafe_request:
        emit("outcome", {"kind": "refused"})
        emit("replies", {"items": ["Suggest a vegetarian main", "Suggest something spicy"]})
        return "That dish conflicts with your allergy settings. A separately prepared vegetarian main is one direction to explore. " + ALLERGY_NOTE

    if intent.quantity_edit or intent.less_spicy:
        clear_preview()
        cart = await call("view_cart")
        if len(cart["items"]) != 1:
            emit("outcome", {"kind": "clarify"})
            return "Which dish would you like me to change?"
        old = cart["items"][0]
        previous = Intent(**state["last_intent"]) if "last_intent" in state else parse_intent(state.get("last_request", ""), profile)
        if intent.quantity_edit:
            if state.get("limit") is not None and old["price"] * intent.quantity > state["limit"]:
                return f"That quantity exceeds the ₹{state['limit']} limit. How many should I keep?"
            await call("add_to_cart", {"dish_id": old["dish_id"], "quantity": intent.quantity, "replace": True})
            return await preview()
        old_menu = await call("get_menu", {"restaurant_id": old["restaurant_id"]})
        old_dish = next(item for item in old_menu["dishes"] if item["id"] == old["dish_id"])
        cap = state.get("limit")
        options = [
            dish for dish in old_menu["dishes"]
            if dish["spice_level"] < old_dish["spice_level"] and item_matches(dish, previous, profile)
            and (previous.eta is None or dish["eta_minutes"] <= previous.eta)
            and (cap is None or dish["price"] * old["quantity"] <= cap)
        ]
        if not options:
            return "I couldn’t find a milder dish that fits your constraints at this restaurant. Try another restaurant?"
        milder = min(options, key=lambda item: (item["spice_level"], item["price"]))
        await call("add_to_cart", {
            "dish_id": milder["id"], "quantity": old["quantity"],
            "replace": True, "remove_dish_id": old["dish_id"],
        })
        emit("dish_added", {"item": suggestion_card(milder, old_menu["restaurant"]).model_dump(),
                            "quantity": old["quantity"]})
        return await preview()

    has_target = any((follow_up, intent.browse, intent.query, intent.restaurant, intent.cuisine, intent.dessert, intent.light,
                      intent.diet, intent.allergens, intent.spice, intent.total is not None, intent.eta))
    if not has_target:
        emit("outcome", {"kind": "clarify"})
        emit("replies", {"items": ["I’m craving something spicy", "Find a light meal", "Suggest a dessert"]})
        return "What kind of food are you in the mood for?"

    model_args = {}
    if os.getenv("GEMINI_API_KEY") and not (follow_up or refined) and (not intent.browse or intent.query or intent.cuisine):
        model_args = await interpret({"search": search_context, "shown": shown})
    question = model_args.pop("question", "")
    model_follow_up = model_args.pop("follow_up", "")
    reply = model_args.pop("reply", "")
    if (reply and not profile["allergens"] and not (intent.restaurant or intent.cuisine or intent.dessert or intent.spice
            or intent.total is not None or intent.pairing or model_args.get("q"))
            and not re.search(r"\b(?:order|add|buy|cart|checkout|track|cancel|get me)\b", text, re.I)
            and safe_conversational_text(reply)):
        metrics["reply_mode"] = "gemini"
        return reply
    roles = model_args.pop("pairing", [])
    if (not intent.pairing and len(roles) == 2 and all(role in ROLE_LABELS and role != "named" for role in roles)):
        intent.pairing = tuple(roles)
        intent.browse = True
    if question and is_catalog_question(question) and not re.search(r"\b(?:order|add|get me)\b", text, re.I):
        answer = await run_in_threadpool(suggested_dish_answer, question, profile, shown, topic)
        if not answer:
            answer = await run_in_threadpool(catalog_answer, question, profile, topic, model_args.get("q", ""))
        message, state["catalog_topic"] = answer
        return message
    if (not follow_up and previous and model_follow_up in {"cheaper", "faster", "any_budget", "more"}
            and not (intent.dessert or intent.spice or intent.cuisine or intent.restaurant or model_args.get("q"))):
        follow_up = model_follow_up
    exclude = set()
    if follow_up:
        intent = replace(previous, browse=True)
        refined = intent
        model_args = {}
        if follow_up == "any_budget":
            intent.total = None
            intent.any_budget = True
        elif follow_up == "more":
            exclude.update(saved.get("exclude", []))
            exclude.update(card["name"].split(" (", 1)[0].casefold() for card in shown)

    clear_preview()
    cart = await call("view_cart")

    # Gemini can interpret an unfamiliar craving, but it cannot override a known dish or constraint.
    craving = model_args.pop("craving", None)
    if (intent.browse and not model_args.get("q") and not intent.restaurant
            and not intent.cuisine and not intent.dessert and intent.spice is None):
        if craving == "dessert":
            intent.dessert = True
            intent.query = ""
        elif craving == "spicy":
            intent.spice = 3
            intent.query = ""
    filters = {"limit": 30}
    if intent.browse and intent.total is None and not intent.any_budget:
        intent.total = int(profile["budget"])
    state["search_context"] = asdict(intent)
    if intent.pairing:
        state.pop("suggestions", None)
        filters = {"limit": 30}
        if intent.eta is not None:
            filters["max_eta_minutes"] = intent.eta
        result = await call("search_restaurants", filters)
        combo_exclude = set(combo_state.get("exclude", [])) if follow_up == "more" else set()
        if follow_up == "more":
            combo_exclude.update(item["combo_id"] for item in combo_state.get("items", []))
        message = await pair_options(intent, cart, result, exclude=combo_exclude, rank=follow_up)
        if message:
            return message
        state.pop("combinations", None)
        partial = replace(intent, query="", dessert=False, pairing=(), spice=None, browse=True)
        role = intent.pairing[0]
        singles = [pair for pair in choices_from(result, partial, profile, cart) if role_match(pair[0], role, intent.spice)]
        if singles and follow_up != "more":
            picks = [suggestion_card(dish, restaurant, role=role, allergy=bool(profile["allergens"])).model_dump()
                     for dish, restaurant in singles[:3]]
            state["suggestions"] = {"items": picks, "intent": asdict(partial), "request": text}
            emit("suggestions", {"items": picks})
            emit("replies", {"items": ["Any budget", "Something milder"] if intent.total is not None else ["Something milder"]})
            if "beverage" in intent.pairing:
                return note + "These snacks are listed. This catalog has no drinks, but lime water is a serving idea outside the menu."
            return note + "These single dishes fit the search. There isn’t a second course that completes the pair under the current filters. You can start with one and adjust the pairing budget." + (f" {ALLERGY_NOTE}" if profile["allergens"] else "")
        if "beverage" in intent.pairing:
            return "There aren’t any drinks listed in this catalog. A snack with lime water is one serving idea. I can look up an available snack if you’d like."
        emit("replies", {"items": ["Any budget", "Something milder"] if intent.total is not None else ["Something milder"]})
        return (note + preparation_idea(intent, profile["allergens"]) + " "
                "The catalog doesn’t have a selectable pairing under these filters. You can change the budget or choose a smaller course.")
    state.pop("combinations", None)
    if intent.restaurant:
        filters["q"] = intent.restaurant
    elif intent.query:
        filters["q"] = intent.query
    if intent.cuisine:
        filters["cuisine"] = intent.cuisine
    if intent.dessert:
        filters["cuisine"] = "Desserts"
    if intent.total is not None:
        remaining = intent.total - cart["total"]
        if remaining < 0:
            emit("outcome", {"kind": "refused"})
            return "Your current cart already exceeds that limit. Remove an item or raise the budget."
        filters["max_price"] = remaining // intent.quantity
    if intent.spice:
        filters["min_spice_level"] = intent.spice
    if intent.eta is not None:
        filters["max_eta_minutes"] = intent.eta
    original_filters = filters.copy()
    original_query = intent.query
    model_query = model_args.get("q", "").strip().casefold()
    if not any(key in filters for key in ("q", "cuisine")) and not intent.dessert:
        filters.update(model_args)
    elif len(intent.query.split()) > 3 and model_query and not intent.restaurant:
        intent.query = model_query
        filters["q"] = model_query
    result = await call("search_restaurants", filters)
    choices = choices_from(result, intent, profile, cart)
    if not choices and filters != original_filters:
        intent.query = original_query
        result = await call("search_restaurants", original_filters)
        choices = choices_from(result, intent, profile, cart)
    if (not choices and not intent.restaurant and original_query and model_query
            and model_query != original_query and len(original_query.split()) <= 3
            and SequenceMatcher(None, original_query, model_query).ratio() >= 0.8):
        intent.query = model_query
        result = await call("search_restaurants", {**original_filters, "q": model_query})
        choices = choices_from(result, intent, profile, cart)
        if choices:
            intent.browse = True
            if intent.total is None and not intent.any_budget:
                intent.total = int(profile["budget"])
                choices = choices_from(result, intent, profile, cart)
    if exclude:
        choices = [(dish, restaurant) for dish, restaurant in choices
                   if dish["name"].split(" (", 1)[0].casefold() not in exclude]
    if intent.protein:
        choices = [pair for pair in choices if protein_ingredient(pair[0]["name"])]
    state["search_context"] = asdict(intent)
    if not choices:
        emit("outcome", {"kind": "refused"})
        if not refined:
            state.pop("suggestions", None)
        if intent.browse:
            replies = ["Any budget"] if intent.total is not None else []
            if intent.spice:
                replies.append("Something milder")
            if replies:
                emit("replies", {"items": replies})
        if exclude:
            return "You’ve seen the dishes I could find with those preferences. What would you like to change?"
        if not intent.restaurant and (intent.query or intent.cuisine):
            broader = await call("search_restaurants", {k: v for k, v in original_filters.items() if k not in {"q", "cuisine"} or k == "cuisine" and intent.dessert})
            named = catalog_names([row for menu in broader["restaurants"] for row in menu["dishes"]], catalog_terms(text), "name")
            if len(named) == 2 and re.search(r"\b(?:and|with|plus)\b", text, re.I):
                pairing = replace(intent, pairing=("named", "named"), pair_names=tuple(name.casefold() for name in named), browse=True)
                message = await pair_options(pairing, cart, broader)
                if message:
                    return message
            alternate_intent = replace(intent, query="", cuisine="", browse=True)
            if alternate_intent.total is None and not alternate_intent.any_budget:
                alternate_intent.total = int(profile["budget"])
            alternatives = choices_from(broader, alternate_intent, profile, cart)
            if intent.protein:
                alternatives = [pair for pair in alternatives if protein_ingredient(pair[0]["name"])]
            similar = [pair for pair in alternatives if any(part in pair[0]["name"].casefold() for part in intent.query.split() if len(part) > 3)]
            if alternatives:
                picks = [card.model_dump() for card in suggestion_cards(similar or alternatives)]
                state["suggestions"] = {"items": picks, "request": text, "intent": asdict(alternate_intent), "exclude": []}
                emit("suggestions", {"items": picks})
                emit("replies", {"items": ["More options", "Something cheaper"]})
                return (note + ("I found these similar menu items" if similar else "These are different dishes available in your city")
                        + f": {', '.join(card['name'] for card in picks)}. They fit the remaining filters." +
                        (f" {ALLERGY_NOTE}" if profile["allergens"] else ""))
        if refined:
            return "I couldn’t find a match with that change and your earlier preferences. What would you like to adjust?"
        if intent.restaurant:
            emit("replies", {"items": ["What restaurants are open?", "Suggest some dishes"]})
            return "That restaurant isn’t orderable for this search. I can show open restaurants or look for a similar meal nearby."
        if intent.dessert:
            if "dairy" in profile["allergens"]:
                emit("replies", {"items": ["Find a light meal", "What should I ask the restaurant?"]})
                return ("I couldn’t find a dessert within these filters. " + preparation_idea(intent, profile["allergens"])
                        + " That’s an idea to ask about. I can also help you find a light meal from the menu.")
            return "I couldn’t find a dessert within these filters. One idea is a smaller sweet course. This menu has fixed portions, so I can check what’s available at another budget."
        if intent.spice and intent.total is not None:
            return f"I couldn’t find a spicy option within ₹{intent.total:,} that fits your preferences. What budget should I try?"
        emit("replies", {"items": ["Suggest some dishes", "Which cuisines are available?"]})
        return preparation_idea(intent, profile["allergens"]) + " I can show dishes or cuisines listed nearby, with your allergy restrictions still applied."
    if intent.browse:
        alternate = None
        rank = {"cheaper": "price", "faster": "eta_minutes"}.get(follow_up)
        if rank:
            choices.sort(key=lambda pair: pair[0][rank])
            best = choices[0][0][rank]
            previous_best = min((card[rank] for card in shown), default=None)
            if previous_best is not None and best >= previous_best:
                choices = [pair for pair in choices if pair[0][rank] == best]
                alternate = (f"₹{best:,} is already the lowest price I found for that search." if rank == "price"
                             else f"{best} minutes is already the shortest estimated delivery I found for that search.")
            elif previous_best is not None:
                choices = [pair for pair in choices if pair[0][rank] < previous_best]
        picks = [card.model_dump() for card in suggestion_cards(choices, prefer_variety=rank is None)]
        state.pop("combinations", None)
        state["suggestions"] = {"items": picks, "request": text, "intent": asdict(intent),
                                "cart_total": cart["total"], "exclude": sorted(exclude)}
        state.pop("catalog_topic", None)
        emit("suggestions", {"items": picks})
        replies = ["Something cheaper", "Something faster", "More options"]
        if profile["allergens"]:
            replies = ["What should I ask the restaurant?", *replies[:2]] if declared else replies
        emit("replies", {"items": replies})
        if alternate:
            return alternate + " You can pick one below or change what I’m looking for."
        pick = picks[0]
        if declared:
            options = "\n".join(f"• {card['name']} from {card['restaurant_name']} — ₹{card['price']:,}" for card in picks[:2])
            return (f"{note}I’d start by checking these menu options. Their listed tags and dish names "
                    f"didn’t flag your saved allergens.\n\n{options}\n\n"
                    f"{ALLERGY_NOTE} Want help writing a quick question to the restaurant?")
        if follow_up == "any_budget":
            opening = "With the budget cap removed, I’d suggest"
        else:
            opening = "I found something sweet" if intent.dessert else "Here’s a spicy option" if intent.spice else "I’d start with"
        return (f"{note}{opening}: {pick['name']} from {pick['restaurant_name']}. "
                f"It’s ₹{pick['price']:,} and takes about {pick['eta_minutes']} minutes. "
                + ("These dishes name a protein-containing ingredient. The menu doesn’t list protein amounts. " if intent.protein else "")
                + (ALLERGY_NOTE if profile["allergens"] else "Tap a dish to add it, or ask for cheaper or faster options."))
    if not await cart_matches_request(cart, intent, profile, call):
        emit("outcome", {"kind": "clarify"})
        return "An item already in your cart conflicts with this request. Would you like to remove it?"

    dish, restaurant = choices[0]
    await call("add_to_cart", {"dish_id": dish["id"], "quantity": intent.quantity})
    emit("dish_added", {"item": suggestion_card(dish, restaurant).model_dump(), "quantity": intent.quantity})
    emit("partial", {"text": f"I added {intent.quantity} × {dish['name']}. Preparing your preview…"})
    state["last_request"] = text
    state["last_intent"] = asdict(intent)
    state["limit"] = intent.total
    if intent.cuisine == "Chinese" and "soy" in profile["allergens"]:
        emit("outcome", {"kind": "alternative"})
    message = await preview()
    return f"I added {intent.quantity} × {dish['name']} from {restaurant['name']}. {message}"


@router.get("/genie/state")
def genie_state(user_id: CurrentUser) -> dict:
    state = read_state(user_id)
    pending = state.get("pending")
    return {
        "preview": pending if preview_active(pending) else None,
        "order": state.get("order"),
        "mode": "gemini" if os.getenv("GEMINI_API_KEY") else "guided",
    }


@router.get("/genie/suggestions")
def genie_suggestions(database: Connection, user_id: CurrentUser) -> SuggestionList:
    customer = get_customer(database, user_id)
    cart = view_cart(database, user_id).model_dump()
    filters = SearchFilters(limit=30, max_price=max(0, int(customer["budget"]) - cart["total"]))
    result = search_restaurants(database, user_id, filters).model_dump()
    return SuggestionList(items=starter_choices(result, customer, cart))


@router.post("/genie/chat")
async def chat(turn: Turn, request: Request, user_id: CurrentUser,
               auth: Annotated[HTTPAuthorizationCredentials, Depends(bearer)]) -> StreamingResponse:
    async def events():
        queue = asyncio.Queue()

        def emit(event: str, data: dict):
            queue.put_nowait((event, data))

        async def run():
            metrics = {"mode": "guided", "tool_calls": 0, "estimated_cost_usd": 0}
            try:
                async with locks[user_id.int % len(locks)]:
                    state = await run_in_threadpool(read_state, user_id)
                    profile = await run_in_threadpool(chat_profile, user_id)
                    recommendations = {}

                    def emit_turn(event: str, data: dict):
                        if event in {"suggestions", "combinations"}:
                            recommendations.update(kind=event, count=len(data["items"]))
                        emit(event, data)

                    async def persist():
                        await run_in_threadpool(save_state, user_id, state)

                    async with tool_session(request.app, auth.credentials) as session:
                        async def call(name, args=None):
                            args = args or {}
                            metrics["tool_calls"] += 1
                            emit("tool", {"name": name, "status": "running",
                                          "args": {k: v for k, v in args.items() if k != "confirmation_id"}})
                            result = await session.call_tool(name, args)
                            if result.isError:
                                error = result.content[0].text if result.content else "The tool could not complete."
                                emit("tool", {"name": name, "status": "error", "message": error})
                                raise ToolFailure(error)
                            data = result.structuredContent
                            completed = {"name": name, "status": "done"}
                            if name in {"view_cart", "add_to_cart", "preview_order"}:
                                cart = data["cart"] if name == "preview_order" else data
                                completed["cart_summary"] = {
                                    "quantity": sum(item["quantity"] for item in cart["items"]),
                                    "total": cart["total"],
                                }
                            emit("tool", completed)
                            if name in {"view_cart", "add_to_cart"}:
                                emit("cart", data)
                            return data

                        try:
                            answer = await assistant_turn(turn, state, profile, call, emit_turn, persist, metrics, user_id)
                        except ToolFailure as error:
                            answer = str(error)
                        if turn.action == "message" and recommendations.get("count") and os.getenv("GEMINI_API_KEY"):
                            try:
                                opening, usage = await model_opening(turn.text, {
                                    **recommendations, "recent_turns": state.get("recent_turns", []),
                                })
                                record_reply_usage(metrics, usage)
                                if safe_conversational_text(opening, opening=True):
                                    metrics["reply_mode"] = "gemini"
                                    answer = f"{opening}\n\n{answer}"
                                else:
                                    metrics["reply_mode"] = "guided_fallback"
                            except (httpx.HTTPError, ValueError, KeyError, IndexError, AttributeError, TypeError):
                                metrics.update(reply_mode="guided_fallback", estimated_cost_usd=None)
                        if turn.action == "message" and turn.text:
                            history = state.get("recent_turns", [])[-3:]
                            state["recent_turns"] = [*history, {"user": turn.text[:260], "assistant": answer[:350]}]
                        await persist()
                        emit("message", {"text": answer})
            except Exception:
                emit("error", {"message": "Genie couldn’t complete this request. Please try again."})
            finally:
                emit("done", metrics)

        task = asyncio.create_task(run())
        try:
            while True:
                event, data = await queue.get()
                yield packet(event, data)
                if event == "done":
                    break
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.get("/orders/{order_id}/events")
async def order_events(order_id: UUID, user_id: CurrentUser) -> StreamingResponse:
    first = await run_in_threadpool(track_snapshot, user_id, order_id)

    async def events():
        current = first
        last_status = None
        for _ in range(45):
            if current["status"] != last_status:
                yield packet("order", current)
                last_status = current["status"]
            if current["status"] in TERMINAL_STATES:
                break
            await asyncio.sleep(1)
            current = await run_in_threadpool(track_snapshot, user_id, order_id)

    return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)
