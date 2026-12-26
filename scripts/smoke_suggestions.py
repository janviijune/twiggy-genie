"""Verify starter suggestions and the chat browse-to-preview flow."""

import argparse
import asyncio

import httpx

from eval_genie import events, last_event


async def check(origin):
    async with httpx.AsyncClient(base_url=origin, timeout=25) as client:
        profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}

        async def mint(**overrides):
            response = await client.post("/api/eval/token", json={**profile, **overrides})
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

        token = await mint()
        headers = {"Authorization": f"Bearer {token}"}
        trace = await events(client, "/api/genie/chat", token, {"text": "want to eat spicy foof"})
        spicy = last_event(trace, "suggestions")["items"]
        assert spicy and last_event(trace, "preview") is None
        assert last_event(trace, "replies")["items"] == ["Something cheaper", "Something faster", "More options"]
        assert spicy[0]["name"] in last_event(trace, "message")["text"]
        trace = await events(client, "/api/genie/chat", token, {"text": "under ₹300"})
        refined = last_event(trace, "suggestions")["items"]
        assert refined and all(item["price"] < 300 for item in refined)
        for item in refined:
            response = await client.get(f"/api/restaurants/{item['restaurant_id']}/menu", headers=headers)
            response.raise_for_status()
            dish = next(dish for dish in response.json()["dishes"] if dish["id"] == item["dish_id"])
            assert dish["spice_level"] >= 3 and dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
        trace = await events(client, "/api/genie/chat", token, {
            "action": "select_suggestion", "dish_id": refined[0]["dish_id"],
        })
        preview = last_event(trace, "preview")
        assert preview["cart"]["total"] < 300 and last_event(trace, "order") is None

        async def ask(text):
            trace = await events(client, "/api/genie/chat", token, {"text": text})
            assert last_event(trace, "error") is None and last_event(trace, "order") is None
            assert all(event not in {"cart", "preview_cleared", "dish_added"} for event, _ in trace)
            return last_event(trace, "message")["text"]

        counts = await ask("How many restaurants are in the catalog?")
        assert "120 restaurants" in counts and "3,000 menu entries" in counts
        assert "Mumbai" in await ask("Which cities do you cover?")
        answer = await ask("What spicy vegetarian dishes are available under ₹300 in Bengaluru?")
        assert "Here’s what I found in the catalog" in answer and "₹" in answer
        answer = await ask("How much is Mysore Masala Dosa in Bengaluru?")
        assert "Mysore Masala Dosa" in answer and "₹" in answer
        answer = await ask("And the allergens?")
        assert "Mysore Masala Dosa" in answer and "Listed allergen tags" in answer
        answer = await ask("What are the hours for Chaat Hub 1?")
        response = await client.get("/api/restaurants/R001/menu", headers=headers)
        response.raise_for_status()
        assert response.json()["restaurant"]["open_hours"] in answer
        assert "doesn’t include nutrition" in await ask("How many calories are in it?")
        current = await client.get("/api/genie/state", headers=headers)
        current.raise_for_status()
        assert current.json()["preview"]["confirmation_id"] == preview["confirmation_id"]

        token = await mint(city="Pune")
        trace = await events(client, "/api/genie/chat", token, {"text": "hi want to eat sweet"})
        desserts = last_event(trace, "suggestions")["items"]
        assert desserts and all(item["cuisine"] == "Desserts" for item in desserts)
        assert "chilli paneer" not in last_event(trace, "message")["text"].casefold()
        assert last_event(trace, "preview") is None and last_event(trace, "order") is None
        trace = await events(client, "/api/genie/chat", token, {"text": "what else?"})
        more = last_event(trace, "suggestions")
        if more:
            assert all(item["cuisine"] == "Desserts" for item in more["items"])
            assert not {item["name"].split(" (")[0] for item in desserts}.intersection(
                item["name"].split(" (")[0] for item in more["items"]
            )
        else:
            assert last_event(trace, "outcome") == {"kind": "refused"}
        trace = await events(client, "/api/genie/chat", token, {"text": "hi want to eat sweet under ₹1"})
        assert last_event(trace, "suggestions") is None and last_event(trace, "preview") is None
        assert "couldn’t find a dessert" in last_event(trace, "message")["text"]

        token = await mint()

        async def chat(text):
            trace = await events(client, "/api/genie/chat", token, {"text": text})
            assert last_event(trace, "error") is None and last_event(trace, "order") is None
            return trace

        trace = await chat("sweet")
        floor = min(card["price"] for card in last_event(trace, "suggestions")["items"])
        trace = await chat("Something cheaper")
        assert f"₹{floor} is already the lowest price" in last_event(trace, "message")["text"]
        assert all(card["price"] == floor for card in last_event(trace, "suggestions")["items"])
        trace = await chat("i want to eat somthing spicy")
        assert last_event(trace, "suggestions")["items"]
        trace = await chat("with any bdegt")
        assert "budget cap removed" in last_event(trace, "message")["text"]
        picks = last_event(trace, "suggestions")["items"]
        for item in picks:
            response = await client.get(f"/api/restaurants/{item['restaurant_id']}/menu",
                                        headers={"Authorization": f"Bearer {token}"})
            response.raise_for_status()
            dish = next(dish for dish in response.json()["dishes"] if dish["id"] == item["dish_id"])
            assert dish["spice_level"] >= 3 and dish["veg_type"] == "veg" and "peanut" not in dish["allergens"]
        trace = await chat("Could you check if the first pick has dairy?")
        first = picks[0]
        answer = last_event(trace, "message")["text"]
        assert first["name"] in answer and first["restaurant_name"] in answer and f"₹{first['price']:,}" in answer
        assert "Listed allergen tags" in answer
        trace = await chat("Which of those is fastest?")
        fastest = min(picks, key=lambda card: card["eta_minutes"])
        assert fastest["name"] in last_event(trace, "message")["text"]
        trace = await chat("And the allergens?")
        assert fastest["name"] in last_event(trace, "message")["text"]
        assert "Listed allergen tags" in last_event(trace, "message")["text"]

        token = await mint(budget=1)
        trace = await chat("i want to eat somthing spicy")
        assert last_event(trace, "suggestions") is None
        assert "Any budget" in last_event(trace, "replies")["items"]
        trace = await chat("with any bdegt")
        choice = last_event(trace, "suggestions")["items"][0]
        trace = await events(client, "/api/genie/chat", token, {
            "action": "select_suggestion", "dish_id": choice["dish_id"],
        })
        assert last_event(trace, "preview")["cart"]["total"] == choice["price"] > 1
        assert last_event(trace, "order") is None
    print("Starter cards, chat options, and photo metadata for exact-dish previews passed.")
    print("Casual typo, budget follow-up, and retained spice, diet, and allergen constraints passed.")
    print("Catalog facts, multi-turn allergen questions, and read-only cart state passed.")
    print("Sweet cravings, non-repeating dessert follow-ups, and the no-match dessert response passed.")
    print("Lowest-price explanation, typo recovery, and budget removal after an empty search passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    asyncio.run(check(parser.parse_args().origin.rstrip("/")))
