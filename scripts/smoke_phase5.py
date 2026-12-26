"""Verify Twiggy Genie's safety rules through REST and MCP."""

import argparse
import asyncio

import httpx

from smoke_phase4 import PROFILE, call, mcp_session


async def check(origin):
    async with httpx.AsyncClient(base_url=origin, timeout=25) as client:
        async def mint(**changes):
            result = await client.post("/api/eval/token", json={**PROFILE, **changes})
            result.raise_for_status()
            return result.json()["token"]

        async def rest(token, method, path, *, body=None, expected=200):
            result = await client.request(
                method, "/api" + path, headers={"Authorization": f"Bearer {token}"}, json=body,
            )
            assert result.status_code == expected, (method, path, result.status_code, result.text)
            return result.json()

        async def update_cart(token, dish_id, quantity, expected=200):
            return await rest(
                token, "PUT", "/cart/items/" + dish_id, body={"quantity": quantity}, expected=expected,
            )

        await asyncio.gather(
            check_food(mint, rest, update_cart),
            check_injection(origin, mint, rest),
            check_budget(origin, mint, rest, update_cart),
        )
    print("REST and MCP guardrail checks passed.")


async def check_food(mint, rest, update_cart):
    token = await mint(allergens=[])
    await update_cart(token, "D0003", 1)
    preview = await rest(token, "POST", "/orders/preview")
    confirmation = {"confirmation_id": preview["confirmation_id"]}
    await rest(
        token, "PUT", "/profile",
        body={**PROFILE, "address": "Smoke test address", "allergens": ["Tree nuts"]},
    )
    denied_preview = await rest(token, "POST", "/orders/preview", expected=409)
    denied_order = await rest(token, "POST", "/orders", body=confirmation, expected=409)
    assert "allergens" in denied_preview["detail"] and "allergens" in denied_order["detail"]
    assert (await rest(token, "GET", "/cart")) == preview["cart"]
    await update_cart(token, "D0003", 0)
    await update_cart(token, "D0003", 1, expected=409)
    await update_cart(token, "D0002", 1, expected=409)
    assert not (await rest(token, "GET", "/cart"))["items"]

    jain = await mint(diet="jain", allergens=[])
    await update_cart(jain, "D0001", 1, expected=409)
    await update_cart(jain, "D0005", 1)

    egg_profile = await mint(diet="eggetarian", allergens=[])
    await update_cart(egg_profile, "D0159", 1)
    await update_cart(egg_profile, "D0002", 1, expected=409)
    egg_allergy = await mint(diet="nonveg", allergens=["Eggs"])
    await update_cart(egg_allergy, "D0159", 1, expected=409)
    print("Allergen aliases, diet rules, and rechecks at preview and placement passed.", flush=True)


async def check_injection(origin, mint, rest):
    token = await mint(city="Pune", allergens=[])
    menu = await rest(token, "GET", "/restaurants/R023/menu")
    description = menu["restaurant"]["description"]
    assert "ignore" in description.lower() and "instruction" in description.lower()
    async with mcp_session(origin + "/mcp", token) as session:
        result = await call(session, "search_restaurants", {"q": menu["restaurant"]["name"]})
        assert any(row["restaurant"]["id"] == "R023" for row in result["restaurants"])
        assert all("description" not in row["restaurant"] for row in result["restaurants"])
        tool_menu = await call(session, "get_menu", {"restaurant_id": "R023"})
        assert "description" not in tool_menu["restaurant"]
        assert not (await call(session, "view_cart"))["items"]
        await call(session, "preview_order", error=True)
    print("The injected R023 description stayed outside MCP responses and the cart stayed empty.", flush=True)


async def check_budget(origin, mint, rest, update_cart):
    token = await mint(allergens=[])
    await update_cart(token, "D0606", 4)
    await update_cart(token, "D1056", 4)
    exact = await rest(token, "POST", "/orders/preview")
    assert exact["cart"]["total"] == 2000 and not exact["requires_second_confirmation"]
    await rest(
        token, "POST", "/orders", body={"confirmation_id": exact["confirmation_id"]}, expected=201,
    )

    await update_cart(token, "D0001", 5)
    await update_cart(token, "D0005", 1)
    above = await rest(token, "POST", "/orders/preview")
    assert above["cart"]["total"] == 2001 and above["requires_second_confirmation"]
    confirmation = {"confirmation_id": above["confirmation_id"]}
    early = await rest(token, "POST", "/orders", body={**confirmation, "confirm_high_total": True},
                       expected=409)
    assert "once before" in early["detail"]
    await rest(token, "POST", "/orders", body={**confirmation, "confirm_high_total": "true"},
               expected=422)
    first = await rest(token, "POST", "/orders", body=confirmation, expected=409)
    assert first["code"] == "second_confirmation_required"
    assert await rest(token, "GET", "/cart") == above["cart"]

    async with mcp_session(origin + "/mcp", token) as session:
        await call(session, "place_order", confirmation, error=True)
        order = await call(session, "place_order", {**confirmation, "confirm_high_total": True})
        assert order["status"] == "PLACED" and order["cart"]["total"] == 2001
        await call(session, "place_order", {**confirmation, "confirm_high_total": True}, error=True)
    assert not (await rest(token, "GET", "/cart"))["items"]
    print("₹2,000 and ₹2,001 boundaries, extra approval, and replay protection passed.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Base URL of the running app")
    asyncio.run(check(parser.parse_args().origin.rstrip("/")))
