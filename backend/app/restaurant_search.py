from math import asin, ceil, cos, radians, sin, sqrt
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field

from backend.app.database import Database

CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Chennai": (13.0827, 80.2707),
    "Pune": (18.5204, 73.8567),
}
ALLOWED_DISH_TYPES = {
    "veg": {"veg"},
    "jain": {"veg"},
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int


class Restaurant(RestaurantSummary):
    description: str


class Dish(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int


class Menu(BaseModel):
    restaurant: Restaurant
    dishes: list[Dish]
    eta_uses_city_center: bool


class SearchResult(BaseModel):
    restaurants: list[Menu]


class SearchFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    q: str | None = Field(default=None, max_length=100)
    cuisine: str | None = Field(default=None, max_length=100)
    veg: bool | None = None
    max_price: int | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0, le=5)
    max_eta_minutes: int | None = Field(default=None, ge=0)
    min_spice_level: int | None = Field(default=None, ge=0, le=5)
    open_only: bool = True
    limit: int = Field(default=10, ge=1, le=30)


def get_customer(database: Database, user_id: UUID, *, lock: bool = False) -> dict:
    query = """SELECT address, city, diet, allergens, budget, delivery_lat, delivery_lng, cart_version
               FROM users WHERE id = %s"""
    if lock:
        query += " FOR UPDATE"
    customer = database.execute(query, (user_id,)).fetchone()
    if customer is None:
        raise HTTPException(401, "The account is unavailable.")
    return customer


def compatible(dish: dict, customer: dict) -> bool:
    if dish["veg_type"] not in ALLOWED_DISH_TYPES[customer["diet"]]:
        return False
    if customer["diet"] == "jain" and not dish["jain_friendly"]:
        return False
    allergens = set(dish["allergens"])
    if dish["veg_type"] == "egg":
        allergens.add("egg")
    return allergens.isdisjoint(customer["allergens"])


def travel_minutes(restaurant: dict, customer: dict) -> int:
    delivery_lat, delivery_lng = CITY_CENTERS[customer["city"]]
    if customer["delivery_lat"] is not None:
        delivery_lat = customer["delivery_lat"]
        delivery_lng = customer["delivery_lng"]

    lat1, lat2 = radians(restaurant["lat"]), radians(delivery_lat)
    delta_lat = lat2 - lat1
    delta_lng = radians(delivery_lng - restaurant["lng"])
    haversine = sin(delta_lat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(delta_lng / 2) ** 2
    km = 2 * 6371 * asin(sqrt(min(1, haversine)))
    return ceil(km * 60 / 20)


def get_menu(database: Database, user_id: UUID, restaurant_id: str) -> Menu:
    customer = get_customer(database, user_id)
    restaurant = database.execute(
        "SELECT * FROM restaurants WHERE id = %s", (restaurant_id,)
    ).fetchone()
    if restaurant is None:
        raise HTTPException(404, "Restaurant not found.")
    travel = travel_minutes(restaurant, customer)
    dishes = database.execute(
        "SELECT * FROM dishes WHERE restaurant_id = %s ORDER BY id", (restaurant_id,)
    )
    return Menu(
        restaurant=Restaurant.model_validate(restaurant),
        dishes=[Dish(**dish, eta_minutes=dish["prep_minutes"] + travel) for dish in dishes],
        eta_uses_city_center=customer["delivery_lat"] is None,
    )


def search_restaurants(database: Database, user_id: UUID, filters: SearchFilters) -> SearchResult:
    customer = get_customer(database, user_id)
    rows = database.execute(
        """SELECT to_jsonb(r) AS restaurant, d.* FROM restaurants r
           JOIN dishes d ON d.restaurant_id = r.id
           WHERE r.city = %s ORDER BY r.rating DESC, r.id, d.id""",
        (customer["city"],),
    )
    menus = {}
    keyword = (filters.q or "").casefold()
    cuisine = (filters.cuisine or "").casefold()
    for row in rows:
        restaurant = row["restaurant"]
        if filters.open_only and not restaurant["is_open"]:
            continue
        if cuisine not in restaurant["cuisine"].casefold():
            continue
        if filters.min_rating is not None and restaurant["rating"] < filters.min_rating:
            continue
        names = f"{restaurant['name']} {restaurant['cuisine']} {row['name']}".casefold()
        if not all(word in names for word in keyword.split()):
            continue
        if filters.veg is not None and (row["veg_type"] == "veg") != filters.veg:
            continue
        if filters.max_price is not None and row["price"] > filters.max_price:
            continue
        if filters.min_spice_level is not None and row["spice_level"] < filters.min_spice_level:
            continue
        if not compatible(row, customer):
            continue
        eta = row["prep_minutes"] + travel_minutes(restaurant, customer)
        if filters.max_eta_minutes is not None and eta > filters.max_eta_minutes:
            continue
        if restaurant["id"] not in menus:
            if len(menus) == filters.limit:
                break
            menus[restaurant["id"]] = Menu(
                restaurant=Restaurant.model_validate(restaurant),
                dishes=[],
                eta_uses_city_center=customer["delivery_lat"] is None,
            )
        menus[restaurant["id"]].dishes.append(Dish(**row, eta_minutes=eta))
    return SearchResult(restaurants=list(menus.values()))
