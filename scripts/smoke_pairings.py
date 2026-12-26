"""Exercise catalog pairings, conversational preferences, and allergy safety end to end."""

import argparse
import asyncio

import httpx

from eval_genie import events, last_event


async def check(origin):
    async with httpx.AsyncClient(base_url=origin, timeout=30) as client:
        async def mint():
            result = await client.post("/api/eval/token", json={
                "city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 500,
            })
            result.raise_for_status()
            return result.json()["token"]

        token = await mint()
        headers = {"Authorization": f"Bearer {token}"}

        async def ask(text):
            trace = await events(client, "/api/genie/chat", token, {"text": text} if isinstance(text, str) else text)
            assert last_event(trace, "error") is None, trace
            assert last_event(trace, "order") is None
            return trace

        async def verify_pairs(trace, budget, excluded=(), spicy=True):
            payload = last_event(trace, "combinations")
            assert payload and len(payload["items"]) >= 2, trace
            for combo in payload["items"]:
                assert len(combo["items"]) == 2 and combo["total"] <= budget
                assert combo["total"] == sum(item["price"] for item in combo["items"])
                for index, item in enumerate(combo["items"]):
                    response = await client.get(f"/api/restaurants/{item['restaurant_id']}/menu", headers=headers)
                    response.raise_for_status()
                    menu = response.json()
                    row = next(dish for dish in menu["dishes"] if dish["id"] == item["dish_id"])
                    assert (row["name"], row["price"]) == (item["name"], item["price"])
                    assert menu["restaurant"]["is_open"] and row["veg_type"] == "veg"
                    assert set(row["allergens"]).isdisjoint(excluded)
                    if spicy and index == 0:
                        assert row["spice_level"] >= 3
            return payload["items"]

        sweet = await ask("Something sweet")
        assert all(item["cuisine"] == "Desserts" for item in last_event(sweet, "suggestions")["items"])
        assert last_event(await ask("Something spicy"), "suggestions")
        await verify_pairs(await ask("But I also want something sweet"), 500)

        allergy = await ask("And I'm allergic to peanuts.")
        assert "Cross-contact is unverified" in last_event(allergy, "combinations")["warning"]
        await verify_pairs(allergy, 500, {"peanut"})
        await verify_pairs(await ask("Vegetarian spicy and sweet combination"), 500, {"peanut"})
        await verify_pairs(await ask("My budget is ₹400"), 400, {"peanut"})
        dairy = await ask("Without dairy")
        assert not last_event(dairy, "combinations")  # The tracked desserts here contain dairy or peanut.
        assert "filters" in last_event(dairy, "message")["text"]
        alternate = await ask("Suggest Ethiopian food")
        assert last_event(alternate, "suggestions") and "different dishes" in last_event(alternate, "message")["text"]
        assert "no drinks" in last_event(await ask("A snack and a beverage"), "message")["text"]

        await verify_pairs(await ask("I’m allergic to peanuts and cashews. Suggest a spicy and sweet combo under 400"),
                           399, {"peanut", "tree_nut"})
        cheaper = await verify_pairs(await ask("An affordable spicy and sweet pairing under 350"), 349, {"peanut", "tree_nut"})
        swapped = await ask({"action": "swap_combo", "combo_id": cheaper[0]["combo_id"], "slot": 1})
        options = last_event(swapped, "combinations")["items"]
        assert all(option["items"][0]["dish_id"] == cheaper[0]["items"][0]["dish_id"] for option in options)
        assert all(option["items"][1]["dish_id"] != cheaper[0]["items"][1]["dish_id"] for option in options)
        picked = await ask({"action": "select_combo", "combo_id": options[0]["combo_id"]})
        preview = last_event(picked, "preview")
        assert preview["cart"]["total"] == options[0]["total"]
        assert {row["dish_id"] for row in preview["cart"]["items"]} == {item["dish_id"] for item in options[0]["items"]}

        blocked = await ask("I'm allergic to sesame and kiwi.")
        assert "doesn’t track kiwi, sesame" in last_event(blocked, "message")["text"]
        assert not last_event(blocked, "combinations") and not last_event(blocked, "suggestions")
        assert not last_event(await ask("Confirm"), "preview")
        endpoint = await client.put("/api/cart/items/D0001", headers=headers, json={"quantity": 1})
        assert endpoint.status_code == 409
        other = await mint()
        token = other
        headers = {"Authorization": f"Bearer {token}"}
        await verify_pairs(await ask("Something sweet and tangy"), 500, spicy=False)
        await verify_pairs(await ask("Something crispy and creamy"), 500, spicy=False)
        assert last_event(await ask("High protein and low budget"), "suggestions")
        assert last_event(await ask("Healthy and delicious"), "suggestions")
    print("Pairings, contextual swaps, budget changes, catalog alternatives, persistent allergies, and cart guards passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    asyncio.run(check(parser.parse_args().origin.rstrip("/")))
