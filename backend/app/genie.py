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
from backend.app.checkout import track_order, view_cart
from backend.app.database import database_session
from backend.app.genie_catalog import catalog_answer, catalog_vocabulary, is_catalog_question, suggested_dish_answer
from backend.app.genie_intent import Intent, item_matches, parse_intent, refine_suggestions, search_follow_up
from backend.app.genie_model import model_search
from backend.app.restaurant_search import SearchFilters, get_customer, search_restaurants

router = APIRouter(prefix="/api")
locks = [asyncio.Lock() for _ in range(64)]
TERMINAL_STATES = {"DELIVERED", "CANCELLED"}
SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
YES = re.compile(r"(?:yes(?: please)?|confirm(?: the order)?|place (?:the|my) order)[.! ]*$", re.I)
NO = re.compile(r"(?:no(?: thanks)?|do not order|decline|not now)[.! ]*$", re.I)


class Turn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Annotated[str, StringConstraints(strip_whitespace=True, max_length=600)] = ""
    action: Literal["message", "review", "confirm", "decline", "select_starter", "select_suggestion"] = "message"
    dish_id: Annotated[str, StringConstraints(pattern=r"^D[0-9]{4}$")] | None = None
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


def packet(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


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


def suggestion_card(dish: dict, restaurant: dict) -> Suggestion:
    return Suggestion(
        dish_id=dish["id"], name=dish["name"],
        restaurant_id=restaurant["id"], restaurant_name=restaurant["name"],
        cuisine=restaurant["cuisine"], price=dish["price"], eta_minutes=dish["eta_minutes"],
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


async def assistant_turn(turn: Turn, state: dict, profile: dict, call, emit, persist, metrics) -> str:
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

    async def interpret(context):
        try:
            catalog = await run_in_threadpool(catalog_vocabulary, profile["city"])
            args, usage = await model_search(text, profile["city"], profile["diet"], catalog=catalog, context=context)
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
    if intent.unsafe_request:
        emit("outcome", {"kind": "refused"})
        return "That dish conflicts with your allergy settings. Would you like an alternative?"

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
        if refined:
            return "I couldn’t find a match with that change and your earlier preferences. What would you like to adjust?"
        if intent.restaurant:
            return "I couldn’t find an open match for that restaurant in your city. Which other restaurant would you like?"
        if intent.dessert:
            return "I couldn’t find a dessert that fits your preferences and the current budget. What would you like to change?"
        if intent.spice and intent.total is not None:
            return f"I couldn’t find a spicy option within ₹{intent.total:,} that fits your preferences. What budget should I try?"
        return "I couldn’t find a dish that fits those constraints. Is there a different dish or cuisine you’d like?"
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
        state["suggestions"] = {"items": picks, "request": text, "intent": asdict(intent),
                                "cart_total": cart["total"], "exclude": sorted(exclude)}
        state.pop("catalog_topic", None)
        emit("suggestions", {"items": picks})
        emit("replies", {"items": ["Something cheaper", "Something faster", "More options"]})
        if alternate:
            return alternate + " You can pick one below or change what I’m looking for."
        pick = picks[0]
        if follow_up == "any_budget":
            opening = "With the budget cap removed, I’d suggest"
        else:
            opening = "I found something sweet" if intent.dessert else "Here’s a spicy option" if intent.spice else "I’d start with"
        return (f"{opening}: {pick['name']} from {pick['restaurant_name']}. "
                f"It’s ₹{pick['price']:,} and takes about {pick['eta_minutes']} minutes. "
                "Tap a dish to add it, or ask for cheaper or faster options.")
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
                            answer = await assistant_turn(turn, state, profile, call, emit, persist, metrics)
                        except ToolFailure as error:
                            answer = str(error)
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
