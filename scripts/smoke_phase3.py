"""Exercise the commerce API and a full simulated delivery."""

import argparse
from time import monotonic, sleep
from urllib.parse import urlencode

from smoke_phase2 import request


def check(origin):
    profile = {"diet": "veg", "allergens": ["gluten"], "city": "Bengaluru", "budget": 500}

    def mint():
        return request(origin, "/api/eval/token", body=profile, method="POST")["token"]

    token, other_token = mint(), mint()

    def call(path, *, token=token, **kwargs):
        return request(origin, "/api" + path, token=token, **kwargs)

    menu = call("/restaurants/R001/menu")
    assert menu["eta_uses_city_center"]
    dish = next(dish for dish in menu["dishes"] if dish["id"] == "D0001")
    assert dish["eta_minutes"] > dish["prep_minutes"]

    restaurant = menu["restaurant"]
    delivery = {
        **profile, "address": "Smoke test address",
        "delivery_lat": restaurant["lat"], "delivery_lng": restaurant["lng"],
    }
    assert call("/profile", body=delivery, method="PUT") == delivery

    filters = {
        "q": "Mysore Masala Dosa", "cuisine": restaurant["cuisine"], "veg": "true",
        "max_price": dish["price"], "min_rating": restaurant["rating"],
        "max_eta_minutes": dish["prep_minutes"], "min_spice_level": dish["spice_level"],
    }
    results = call("/restaurants/search?" + urlencode(filters))["restaurants"]
    match = next(result for result in results if result["restaurant"]["id"] == "R001")
    assert not match["eta_uses_city_center"]
    exact_dish = next(item for item in match["dishes"] if item["id"] == dish["id"])
    assert exact_dish["eta_minutes"] == dish["prep_minutes"]
    for result in results:
        assert result["restaurant"]["rating"] >= filters["min_rating"]
        assert result["restaurant"]["cuisine"] == filters["cuisine"]
        assert result["restaurant"]["is_open"]
        for item in result["dishes"]:
            assert item["veg_type"] == "veg" and "gluten" not in item["allergens"]
            assert item["price"] <= filters["max_price"]
            assert item["eta_minutes"] <= filters["max_eta_minutes"]
            assert item["spice_level"] >= filters["min_spice_level"]
    assert call("/restaurants/search?max_eta_minutes=0")["restaurants"] == []
    assert call("/restaurants/search?max_price=0")["restaurants"] == []
    assert call("/restaurants/search?min_rating=5")["restaurants"] == []
    assert call("/restaurants/search?cuisine=does-not-exist")["restaurants"] == []
    assert call("/restaurants/search?veg=false")["restaurants"] == []

    put = {"method": "PUT", "body": {"quantity": 1}}
    closed_menu = call("/restaurants/R013/menu")
    assert not closed_menu["restaurant"]["is_open"]
    closed_dish = closed_menu["dishes"][0]["id"]
    closed_name = urlencode({"q": closed_menu["restaurant"]["name"], "open_only": "false"})
    assert any(
        result["restaurant"]["id"] == "R013"
        for result in call("/restaurants/search?" + closed_name)["restaurants"]
    )
    call(f"/cart/items/{closed_dish}", **put, expected=409)
    call("/cart/items/D0002", **put, expected=409)
    call("/cart/items/D0003", **put, expected=409)
    call("/orders/preview", method="POST", expected=409)

    item_path = "/cart/items/D0001"
    cart = call(item_path, **put)
    assert cart["total"] == dish["price"]
    assert call("/cart", token=other_token)["items"] == []
    stale = call("/orders/preview", method="POST")
    call(item_path, method="PUT", body={"quantity": 2})
    call("/orders", method="POST", body={"confirmation_id": stale["confirmation_id"]}, expected=409)

    high_quantity = 2000 // dish["price"] + 1
    call(item_path, method="PUT", body={"quantity": high_quantity})
    high = call("/orders/preview", method="POST")
    assert high["requires_second_confirmation"] and high["above_budget"]
    call("/orders", method="POST", body={"confirmation_id": high["confirmation_id"]}, expected=409)

    call(item_path, method="PUT", body={"quantity": 0})
    assert not call("/cart")["items"]
    call(item_path, **put)
    preview = call("/orders/preview", method="POST")
    placement = {"method": "POST", "body": {"confirmation_id": preview["confirmation_id"]}}
    call("/orders", token=other_token, **placement, expected=404)
    order = call("/orders", **placement, expected=201)
    assert order["status"] == "PLACED" and order["cart"] == preview["cart"]
    order_path = f"/orders/{order['order_id']}"
    call(order_path, token=other_token, expected=404)
    call(f"{order_path}/cancel", method="POST", token=other_token, expected=404)
    call("/orders", **placement, expected=409)
    assert not call("/cart")["items"]

    observed = [order["status"]]
    deadline = monotonic() + 45
    while observed[-1] != "DELIVERED" and monotonic() < deadline:
        status = call(order_path)["status"]
        if status != observed[-1]:
            observed.append(status)
        if status != "DELIVERED":
            sleep(1)
    assert observed == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], observed
    call(f"{order_path}/cancel", method="POST", expected=409)

    call(item_path, **put)
    preview = call("/orders/preview", method="POST")
    order = call("/orders", method="POST", body={"confirmation_id": preview["confirmation_id"]}, expected=201)
    cancel_path = f"/orders/{order['order_id']}/cancel"
    assert call(cancel_path, method="POST")["status"] == "CANCELLED"
    assert call(cancel_path, method="POST")["status"] == "CANCELLED"
    print("Filters, ETA, menu, cart isolation, confirmation, all five states, and cancellation passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Base URL of the running app")
    check(parser.parse_args().origin.rstrip("/"))
