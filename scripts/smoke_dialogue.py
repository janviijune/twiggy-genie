"""Verify a conversational milk allergy disclosure and follow-up decisions."""

import argparse
import asyncio

import httpx

from eval_genie import events, last_event


async def check(origin, gemini):
    async with httpx.AsyncClient(base_url=origin, timeout=30) as client:
        response = await client.post("/api/eval/token", json={
            "city": "Bengaluru", "diet": "veg", "allergens": ["peanut"], "budget": 500,
        })
        response.raise_for_status()
        token = response.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        async def ask(text):
            trace = await events(client, "/api/genie/chat", token, {"text": text})
            assert last_event(trace, "error") is None, trace
            assert all(last_event(trace, event) is None for event in ("order", "preview", "dish_added"))
            return trace

        trace = await ask("i am allerguc to milk")
        cards = last_event(trace, "suggestions")["items"]
        assert len(cards) >= 2
        answer = last_event(trace, "message")["text"]
        assert "milk and dairy" in answer and "Cross-contact is unverified" in answer
        assert "What should I ask the restaurant?" in last_event(trace, "replies")["items"]
        for card in cards:
            response = await client.get(f"/api/restaurants/{card['restaurant_id']}/menu", headers=headers)
            response.raise_for_status()
            dish = next(dish for dish in response.json()["dishes"] if dish["id"] == card["dish_id"])
            assert not {"dairy", "peanut"}.intersection(dish["allergens"])

        answer = last_event(await ask("What should I ask the restaurant?"), "message")["text"]
        assert "Could you check the full ingredients" in answer and "shares cooking oil" in answer
        assert "milk and dairy" in answer and "ghee" in answer
        answer = last_event(await ask("Which one should I go for?"), "message")["text"]
        assert cards[0]["name"] in answer and cards[0]["restaurant_name"] in answer
        answer = last_event(await ask("Can I eat the first pick?"), "message")["text"]
        assert cards[0]["name"] in answer and "Listed allergen tags" in answer
        trace = await ask("Something spicy")
        assert last_event(trace, "suggestions")["items"]
        assert "Cross-contact is unverified" in last_event(trace, "message")["text"]

        if gemini:
            trace = await ask("Why does cooked rice sometimes turn mushy?")
            assert last_event(trace, "done")["reply_mode"] == "gemini"
            assert "rice" in last_event(trace, "message")["text"].casefold()
            assert last_event(trace, "suggestions") is None
    print("Milk-allergy suggestions, a restaurant message, exact-dish follow-ups, and read-only chat passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    parser.add_argument("--gemini", action="store_true", help="Also test a live Gemini answer about cooking")
    args = parser.parse_args()
    asyncio.run(check(args.origin.rstrip("/"), args.gemini))
