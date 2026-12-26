"""Verify Genie approval isolation, turn edits, and the live tracker."""

import argparse
import asyncio

import httpx

from eval_genie import approval, events, last_event


async def check(origin):
    profile = {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}
    async with httpx.AsyncClient(base_url=origin, timeout=25) as client:
        user = await client.post("/api/eval/token", json=profile)
        user.raise_for_status()
        token = user.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        async def chat(body):
            trace = await events(client, "/api/genie/chat", token, body)
            assert not last_event(trace, "error")
            return trace

        ambiguity = await chat({"text": "make it two"})
        assert last_event(ambiguity, "outcome") == {"kind": "clarify"}
        assert last_event(ambiguity, "message")["text"].count("?") == 1

        first = await chat({"text": "order a dosa"})
        preview = last_event(first, "preview")
        assert "dosa" in preview["cart"]["items"][0]["name"].lower()
        assert last_event(first, "order") is None
        direct = await client.post("/api/orders", headers=headers,
                                   json={"confirmation_id": preview["confirmation_id"]})
        assert direct.status_code == 404

        second = await chat({"text": "make it two"})
        edited = last_event(second, "preview")
        assert edited["cart"]["items"][0]["quantity"] == 2
        assert edited["confirmation_id"] != preview["confirmation_id"]
        assert last_event(await chat(approval(preview)), "order") is None
        assert last_event(await chat({"text": "yes and cancel"}), "order") is None
        review = await chat({"action": "review"})
        reviewed = last_event(review, "preview")
        assert reviewed["cart"] == edited["cart"]
        summaries = {
            data["name"]: data["cart_summary"]
            for name, data in review if name == "tool" and "cart_summary" in data
        }
        assert summaries == {
            name: {"quantity": 2, "total": reviewed["cart"]["total"]}
            for name in ("view_cart", "preview_order")
        }
        placed = last_event(await chat({"text": "yes", "approval_step": 1}), "order")
        assert placed["cart"] == edited["cart"]
        tracker_path = "/api/orders/" + placed["order_id"] + "/events"
        assert (await client.get(tracker_path)).status_code == 401
        stages = [data["status"] for name, data in await events(client, tracker_path, token)
                  if name == "order"]
        assert stages == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"], stages
        print("Clarification, multi-turn edit, bypass rejection, approval, and delivery SSE passed.")

        reply = await client.put("/api/cart/items/D0001", headers=headers, json={"quantity": 6})
        reply.raise_for_status()
        high = last_event(await chat({"action": "review"}), "preview")
        assert high["requires_second_confirmation"] and high["cart"]["total"] > 2000
        first_approval = await chat(approval(high))
        step_two = last_event(first_approval, "preview")
        assert step_two["approval_step"] == 2 and last_event(first_approval, "order") is None
        assert last_event(await chat(approval(high)), "order") is None
        assert last_event(await chat(approval(step_two)), "order")["status"] == "PLACED"
        print("High-total chat requires two distinct approvals.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin")
    asyncio.run(check(parser.parse_args().origin.rstrip("/")))
