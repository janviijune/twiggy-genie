from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse

from backend.app import checkout, restaurant_search
from backend.app.auth import Connection, CurrentUser
from backend.app.checkout import Cart, Order, PlaceOrder, Preview, QuantityChange
from backend.app.restaurant_search import Menu, SearchFilters, SearchResult

router = APIRouter(prefix="/api")


@router.get("/restaurants/search")
def search_restaurants(filters: Annotated[SearchFilters, Query()], database: Connection,
                       user_id: CurrentUser) -> SearchResult:
    return restaurant_search.search_restaurants(database, user_id, filters)


@router.get("/restaurants/names")
def restaurant_names(ids: Annotated[list[str], Query(min_length=1, max_length=120)],
                     database: Connection, user_id: CurrentUser) -> dict[str, str]:
    rows = database.execute("SELECT id, name FROM restaurants WHERE id = ANY(%s)", (ids,))
    return {row["id"]: row["name"] for row in rows}


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, database: Connection, user_id: CurrentUser) -> Menu:
    return restaurant_search.get_menu(database, user_id, restaurant_id)


@router.get("/cart")
def view_cart(database: Connection, user_id: CurrentUser) -> Cart:
    return checkout.view_cart(database, user_id)


@router.put("/cart/items/{dish_id}")
def set_quantity(dish_id: str, body: QuantityChange, database: Connection,
                 user_id: CurrentUser) -> Cart:
    return checkout.set_quantity(database, user_id, dish_id, body.quantity)


@router.post("/orders/preview")
def preview_order(database: Connection, user_id: CurrentUser) -> Preview:
    return checkout.preview_order(database, user_id)


@router.post("/orders", status_code=201, response_model=Order)
def place_order(body: PlaceOrder, database: Connection, user_id: CurrentUser) -> Order | JSONResponse:
    result = checkout.place_order(database, user_id, body)
    if isinstance(result, checkout.SecondConfirmationRequired):
        return JSONResponse(result.model_dump(), status_code=409)
    return result


@router.get("/orders/{order_id}")
def track_order(order_id: UUID, database: Connection, user_id: CurrentUser) -> Order:
    return checkout.track_order(database, user_id, order_id)


@router.post("/orders/{order_id}/cancel")
def cancel_order(order_id: UUID, database: Connection, user_id: CurrentUser) -> Order:
    return checkout.cancel_order(database, user_id, order_id)
