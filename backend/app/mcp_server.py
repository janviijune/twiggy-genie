import os
from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import HTTPException
from fastapi.security.utils import get_authorization_scheme_param
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from psycopg import OperationalError
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from backend.app import checkout, restaurant_search
from backend.app.auth import unauthorized, user_id_for_token
from backend.app.checkout import Cart, Order, PlaceOrder, Preview
from backend.app.database import database_session
from backend.app.restaurant_search import Dish, RestaurantSummary, SearchFilters

MCP_PATH = "/mcp"


def transport_security() -> TransportSecuritySettings:
    hosts = ["localhost", "localhost:*", "127.0.0.1", "127.0.0.1:*"]
    origins = ["http://localhost", "http://localhost:*", "http://127.0.0.1", "http://127.0.0.1:*"]
    for name in ("RAILWAY_PUBLIC_DOMAIN", "MCP_PUBLIC_HOST"):
        host = os.getenv(name)
        if host:
            hosts.append(host)
            origins.append(f"https://{host}")
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True, allowed_hosts=hosts, allowed_origins=origins,
    )


mcp = FastMCP(
    "Twiggy Genie",
    streamable_http_path=MCP_PATH,
    stateless_http=True,
    json_response=True,
    transport_security=transport_security(),
)


def verify_bearer(token: str) -> UUID:
    with database_session() as database:
        return user_id_for_token(database, token)


class RequireBearer:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scheme, token = get_authorization_scheme_param(Headers(scope=scope).get("authorization"))
        try:
            if scheme.lower() != "bearer" or not token:
                raise unauthorized("A bearer token is required.")
            user_id = await run_in_threadpool(verify_bearer, token)
        except HTTPException as error:
            response = JSONResponse({"detail": error.detail}, error.status_code, headers=error.headers)
            await response(scope, receive, send)
            return
        except OperationalError:
            response = JSONResponse({"detail": "The database is unavailable."}, 503)
            await response(scope, receive, send)
            return

        scope.setdefault("state", {})["twiggy_user_id"] = user_id
        await self.app(scope, receive, send)


async def commerce_call[T](operation: Callable[..., T], *args, **kwargs) -> T:
    request = mcp.get_context().request_context.request
    user_id = request.state.twiggy_user_id

    def call() -> T:
        try:
            with database_session() as database:
                return operation(database, user_id, *args, **kwargs)
        except HTTPException as error:
            raise ToolError(error.detail) from None
        except OperationalError:
            raise ToolError("The database is unavailable.") from None

    return await run_in_threadpool(call)


class ToolMenu(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[Dish]
    eta_uses_city_center: bool


class ToolSearchResult(BaseModel):
    restaurants: list[ToolMenu]


READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


@mcp.tool(annotations=READ_ONLY, structured_output=True)
async def search_restaurants(
    q: Annotated[str | None, Field(max_length=100)] = None,
    cuisine: Annotated[str | None, Field(max_length=100)] = None,
    veg: bool | None = None,
    max_price: Annotated[int | None, Field(ge=0)] = None,
    min_rating: Annotated[float | None, Field(ge=0, le=5)] = None,
    max_eta_minutes: Annotated[int | None, Field(ge=0)] = None,
    min_spice_level: Annotated[int | None, Field(ge=0, le=5)] = None,
    open_only: bool = True,
    limit: Annotated[int, Field(ge=1, le=30)] = 10,
) -> ToolSearchResult:
    """Find eligible dishes in the user's city. max_price is per dish in rupees."""
    filters = SearchFilters(
        q=q, cuisine=cuisine, veg=veg, max_price=max_price, min_rating=min_rating,
        max_eta_minutes=max_eta_minutes, min_spice_level=min_spice_level,
        open_only=open_only, limit=limit,
    )
    result = await commerce_call(restaurant_search.search_restaurants, filters)
    return ToolSearchResult.model_validate(result.model_dump())


@mcp.tool(annotations=READ_ONLY, structured_output=True)
async def get_menu(restaurant_id: str) -> ToolMenu:
    """Fetch the complete menu for a catalog restaurant ID such as R001."""
    menu = await commerce_call(restaurant_search.get_menu, restaurant_id)
    return ToolMenu.model_validate(menu.model_dump())


@mcp.tool(structured_output=True)
async def add_to_cart(
    dish_id: str, quantity: Annotated[int, Field(ge=0, le=99)] = 1, replace: bool = False,
    remove_dish_id: str | None = None,
) -> Cart:
    """Add units, set a quantity with replace=true, remove at zero, or swap out remove_dish_id."""
    return await commerce_call(
        checkout.set_quantity, dish_id, quantity, increment=not replace, remove_dish_id=remove_dish_id,
    )


@mcp.tool(annotations=READ_ONLY, structured_output=True)
async def view_cart() -> Cart:
    """Show the current user's cart and estimated delivery time."""
    return await commerce_call(checkout.view_cart)


@mcp.tool(structured_output=True)
async def preview_order() -> Preview:
    """Preview the current cart, total, and ETA. Ask the user to approve this preview."""
    internal = getattr(mcp.get_context().request_context.request.state, "genie_internal", False)
    return await commerce_call(checkout.preview_order, genie=internal)


@mcp.tool(structured_output=True)
async def place_order(
    confirmation_id: UUID, confirm_high_total: Annotated[bool, Field(strict=True)] = False,
) -> Order:
    """Place an approved preview. If asked for a second approval, ask the user before retrying."""
    confirmation = PlaceOrder(confirmation_id=confirmation_id, confirm_high_total=confirm_high_total)
    internal = getattr(mcp.get_context().request_context.request.state, "genie_internal", False)
    result = await commerce_call(checkout.place_order, confirmation, genie=internal)
    if isinstance(result, checkout.SecondConfirmationRequired):
        raise ToolError(result.detail)
    return result


@mcp.tool(annotations=READ_ONLY, structured_output=True)
async def track_order(order_id: UUID) -> Order:
    """Check the status of one of the current user's orders."""
    return await commerce_call(checkout.track_order, order_id)


@mcp.tool(structured_output=True)
async def cancel_order(order_id: UUID) -> Order:
    """Cancel one of the current user's orders while it is placed or accepted."""
    return await commerce_call(checkout.cancel_order, order_id)


mcp_http = RequireBearer(mcp.streamable_http_app())
