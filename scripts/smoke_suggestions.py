"""Verify starter suggestions and the chat browse-to-preview flow."""

import argparse
import asyncio

import httpx

from eval_genie import events, last_event


async def check(origin):
    async with httpx.AsyncClient(base_url=origin, timeout=25) as client:
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}

        async def mint():
            response = await client.post("/api/eval/token", json=profile)
            response.raise_for_status()
            return response.json()["token"]

        token = await mint()
        headers = {"Authorization": f"Bearer {token}"}
        response = await client.get("/api/genie/suggestions", headers=headers)
        response.raise_for_status()
        picks = response.json()["items"]
        assert len(picks) == 3 and all(item["price"] <= profile["budget"] for item in picks)
        for item in picks:
            response = await client.get(f"/api/restaurants/{item['restaurant_id']}/menu", headers=headers)
            response.raise_for_status()
            menu = response.json()
            assert menu["restaurant"]["is_open"] and menu["restaurant"]["city"] == profile["city"]
            dish = next(dish for dish in menu["dishes"] if dish["id"] == item["dish_id"])
            assert dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
        choice = picks[0]
        trace = await events(client, "/api/genie/chat", token, {
            "action": "select_starter", "dish_id": choice["dish_id"],
        })
        assert last_event(trace, "preview")["cart"]["items"][0]["dish_id"] == choice["dish_id"]
        assert last_event(trace, "dish_added")["item"] == choice
        assert last_event(trace, "order") is None

        token = await mint()
        trace = await events(client, "/api/genie/chat", token, {"text": "suggest something"})
        picks = last_event(trace, "suggestions")["items"]
        assert len(picks) == 3 and last_event(trace, "preview") is None
        choice = picks[-1]
        trace = await events(client, "/api/genie/chat", token, {
            "action": "select_suggestion", "dish_id": choice["dish_id"],
        })
        assert last_event(trace, "preview")["cart"]["items"][0]["dish_id"] == choice["dish_id"]
        assert last_event(trace, "dish_added")["item"] == choice
        assert last_event(trace, "order") is None
        token = await mint()
        trace = await events(client, "/api/genie/chat", token, {"text": "order a dosa"})
        added = last_event(trace, "dish_added")["item"]
        assert "dosa" in added["name"].casefold()
        assert added["dish_id"] == last_event(trace, "preview")["cart"]["items"][0]["dish_id"]
    print("Starter cards, chat options, and photo metadata for exact-dish previews passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    asyncio.run(check(parser.parse_args().origin.rstrip("/")))
