from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict, Field

from backend.app.database import Database
from backend.app.food_rules import compatible
from backend.app.restaurant_search import get_customer, travel_minutes

HIGH_TOTAL = 2_000
TIMELINE = (
    (0, "PLACED"),
    (8, "ACCEPTED"),
    (16, "PREPARING"),
    (24, "OUT_FOR_DELIVERY"),
    (32, "DELIVERED"),
)
OrderStatus = Literal["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED", "CANCELLED"]


class QuantityChange(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(ge=0, le=99)


class CartItem(BaseModel):
    dish_id: str
    name: str
    restaurant_id: str
    quantity: int
    price: int
    line_total: int
    eta_minutes: int


class Cart(BaseModel):
    items: list[CartItem]
    total: int
    eta_minutes: int | None
    eta_uses_city_center: bool


class Preview(BaseModel):
    confirmation_id: UUID
    expires_at: datetime
    cart: Cart
    above_budget: bool
    requires_second_confirmation: bool


class PlaceOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: UUID
    confirm_high_total: bool = Field(default=False, strict=True)


class SecondConfirmationRequired(BaseModel):
    code: Literal["second_confirmation_required"] = "second_confirmation_required"
    detail: str = "This order is above ₹2,000. Ask the user to confirm again."


class Order(BaseModel):
    order_id: UUID
    status: OrderStatus
    placed_at: datetime
    cancelled_at: datetime | None
    cart: Cart


def require_orderable(dish: dict, customer: dict) -> None:
    if not dish["is_open"]:
        raise HTTPException(409, "The restaurant is closed.")
    if not compatible(dish, customer):
        raise HTTPException(409, "The dish conflicts with the profile diet or allergens.")


def load_cart(
    database: Database, user_id: UUID, customer: dict, *, validate: bool = False
) -> Cart:
    query = """SELECT d.*, r.is_open, r.lat, r.lng, c.quantity
               FROM cart_lines c JOIN dishes d ON d.id = c.dish_id
               JOIN restaurants r ON r.id = d.restaurant_id
               WHERE c.user_id = %s ORDER BY d.id"""
    if validate:
        query += " FOR SHARE OF d, r"
    items = []
    for row in database.execute(query, (user_id,)):
        if validate:
            require_orderable(row, customer)
        items.append(CartItem(
            dish_id=row["id"],
            name=row["name"],
            restaurant_id=row["restaurant_id"],
            quantity=row["quantity"],
            price=row["price"],
            line_total=row["quantity"] * row["price"],
            eta_minutes=row["prep_minutes"] + travel_minutes(row, customer),
        ))
    return Cart(
        items=items,
        total=sum(item.line_total for item in items),
        eta_minutes=max((item.eta_minutes for item in items), default=None),
        eta_uses_city_center=customer["delivery_lat"] is None,
    )


def view_cart(database: Database, user_id: UUID) -> Cart:
    return load_cart(database, user_id, get_customer(database, user_id))


def advance_cart_version(database: Database, user_id: UUID) -> None:
    database.execute("UPDATE users SET cart_version = cart_version + 1 WHERE id = %s", (user_id,))


def set_quantity(
    database: Database, user_id: UUID, dish_id: str, quantity: int, *,
    increment: bool = False, remove_dish_id: str | None = None,
) -> Cart:
    customer = get_customer(database, user_id, lock=True)
    if remove_dish_id:
        if quantity == 0 or dish_id == remove_dish_id:
            raise HTTPException(409, "Choose a different dish and a positive quantity for the swap.")
        removed = database.execute(
            "DELETE FROM cart_lines WHERE user_id = %s AND dish_id = %s",
            (user_id, remove_dish_id),
        )
        if not removed.rowcount:
            raise HTTPException(409, "The dish to swap is no longer in the cart.")
    if increment and quantity > 0:
        current = database.execute(
            "SELECT quantity FROM cart_lines WHERE user_id = %s AND dish_id = %s",
            (user_id, dish_id),
        ).fetchone()
        if current:
            quantity += current["quantity"]
        if quantity > 99:
            raise HTTPException(409, "The cart supports at most 99 units per dish.")
    if quantity == 0:
        changed = database.execute(
            "DELETE FROM cart_lines WHERE user_id = %s AND dish_id = %s", (user_id, dish_id)
        )
    else:
        dish = database.execute(
            """SELECT d.*, r.is_open FROM dishes d JOIN restaurants r ON r.id = d.restaurant_id
               WHERE d.id = %s FOR SHARE OF d, r""",
            (dish_id,),
        ).fetchone()
        if dish is None:
            raise HTTPException(404, "Dish not found.")
        require_orderable(dish, customer)
        changed = database.execute(
            """INSERT INTO cart_lines (user_id, dish_id, quantity) VALUES (%s, %s, %s)
               ON CONFLICT (user_id, dish_id) DO UPDATE SET quantity = EXCLUDED.quantity
               WHERE cart_lines.quantity <> EXCLUDED.quantity""",
            (user_id, dish_id, quantity),
        )
    if changed.rowcount or remove_dish_id:
        advance_cart_version(database, user_id)
    return load_cart(database, user_id, customer)


def preview_order(database: Database, user_id: UUID, *, genie: bool = False) -> Preview:
    customer = get_customer(database, user_id, lock=True)
    cart = load_cart(database, user_id, customer, validate=True)
    if not cart.items:
        raise HTTPException(409, "The cart is empty.")
    confirmation_id = uuid4()
    record = database.execute(
        """INSERT INTO order_previews (id, user_id, cart_version, snapshot, expires_at, genie_only)
           VALUES (%s, %s, %s, %s, clock_timestamp() + interval '5 minutes', %s)
           RETURNING expires_at""",
        (confirmation_id, user_id, customer["cart_version"], Jsonb(cart.model_dump(mode="json")), genie),
    ).fetchone()
    return Preview(
        confirmation_id=confirmation_id,
        expires_at=record["expires_at"],
        cart=cart,
        above_budget=cart.total > customer["budget"],
        requires_second_confirmation=cart.total > HIGH_TOTAL,
    )


def place_order(
    database: Database, user_id: UUID, confirmation: PlaceOrder, *, genie: bool = False,
) -> Order | SecondConfirmationRequired:
    customer = get_customer(database, user_id, lock=True)
    preview = database.execute(
        """SELECT *, expires_at <= clock_timestamp() AS expired FROM order_previews
           WHERE id = %s AND user_id = %s FOR UPDATE""",
        (confirmation.confirmation_id, user_id),
    ).fetchone()
    if preview is None or preview["genie_only"] != genie:
        raise HTTPException(404, "Order preview not found for this channel.")
    if preview["used_at"]:
        raise HTTPException(409, "The preview is no longer valid. Preview the cart again.")
    if preview["expired"]:
        raise HTTPException(409, "The preview expired. Preview the cart again.")
    cart = load_cart(database, user_id, customer, validate=True)
    if (preview["cart_version"] != customer["cart_version"]
            or cart.model_dump(mode="json") != preview["snapshot"]):
        raise HTTPException(409, "The cart or profile changed. Preview the cart again.")

    if cart.total > HIGH_TOTAL:
        if not confirmation.confirm_high_total:
            first_approval = database.execute(
                """UPDATE order_previews
                   SET first_approved_at = COALESCE(first_approved_at, clock_timestamp())
                   WHERE id = %s AND expires_at > clock_timestamp()
                   RETURNING first_approved_at""",
                (confirmation.confirmation_id,),
            ).fetchone()
            if first_approval is None:
                raise HTTPException(409, "The preview expired. Preview the cart again.")
            return SecondConfirmationRequired()
        if preview["first_approved_at"] is None:
            raise HTTPException(409, "Approve the preview once before the second confirmation.")

    consumed = database.execute(
        """UPDATE order_previews SET used_at = clock_timestamp()
           WHERE id = %s AND expires_at > clock_timestamp() RETURNING used_at""",
        (confirmation.confirmation_id,),
    ).fetchone()
    if consumed is None:
        raise HTTPException(409, "The preview expired. Preview the cart again.")
    order_id = uuid4()
    placed_at = consumed["used_at"]
    database.execute(
        """INSERT INTO orders (id, user_id, snapshot, placed_at) VALUES (%s, %s, %s, %s)""",
        (order_id, user_id, Jsonb(preview["snapshot"]), placed_at),
    )
    database.execute("DELETE FROM cart_lines WHERE user_id = %s", (user_id,))
    advance_cart_version(database, user_id)
    return Order(order_id=order_id, status="PLACED", placed_at=placed_at, cancelled_at=None, cart=cart)


def get_order(database: Database, user_id: UUID, order_id: UUID, *, lock: bool = False) -> dict:
    query = "SELECT * FROM orders WHERE id = %s AND user_id = %s"
    if lock:
        query += " FOR UPDATE"
    order = database.execute(query, (order_id, user_id)).fetchone()
    if order is None:
        raise HTTPException(404, "Order not found.")
    return order


def order_view(order: dict, now: datetime) -> Order:
    elapsed = (now - order["placed_at"]).total_seconds()
    status = "PLACED"
    for seconds, stage in TIMELINE:
        if elapsed >= seconds:
            status = stage
    if order["cancelled_at"]:
        status = "CANCELLED"
    return Order(
        order_id=order["id"],
        status=status,
        placed_at=order["placed_at"],
        cancelled_at=order["cancelled_at"],
        cart=Cart.model_validate(order["snapshot"]),
    )


def track_order(database: Database, user_id: UUID, order_id: UUID) -> Order:
    order = get_order(database, user_id, order_id)
    return order_view(order, datetime.now(timezone.utc))


def cancel_order(database: Database, user_id: UUID, order_id: UUID) -> Order:
    order = get_order(database, user_id, order_id, lock=True)
    now = datetime.now(timezone.utc)
    view = order_view(order, now)
    if view.status == "CANCELLED":
        return view
    if view.status not in {"PLACED", "ACCEPTED"}:
        raise HTTPException(409, "This order can no longer be cancelled.")
    database.execute(
        "UPDATE orders SET cancelled_at = %s WHERE id = %s AND user_id = %s",
        (now, order_id, user_id),
    )
    order["cancelled_at"] = now
    return order_view(order, now)
