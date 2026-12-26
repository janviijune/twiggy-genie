"""Verify the public MCP contract with two throwaway user sessions."""

import argparse
import asyncio
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

TOOLS = {
    "search_restaurants", "get_menu", "add_to_cart", "view_cart",
    "preview_order", "place_order", "track_order", "cancel_order",
}
PROFILE = {"diet": "veg", "allergens": ["gluten"], "city": "Bengaluru", "budget": 500}


@asynccontextmanager
async def mcp_session(url, token):
    headers = {"Authorization": f"Bearer {token}"}
    async with httpx.AsyncClient(headers=headers, timeout=25) as client:
        async with streamable_http_client(url, http_client=client) as (reader, writer, _):
            async with ClientSession(reader, writer) as session:
                await session.initialize()
                yield session


async def call(session, name, args=None, *, error=False):
    result = await session.call_tool(name, args or {})
    assert bool(result.isError) == error, (name, result.content)
    if not error:
        assert result.structuredContent is not None, name
        return result.structuredContent


async def check(origin):
    url = origin + "/mcp"
    async with httpx.AsyncClient(timeout=25) as client:
        for headers in ({}, {"Authorization": "Bearer invalid-token"}):
            result = await client.post(url, headers=headers, json={})
            assert result.status_code == 401
            assert result.headers["WWW-Authenticate"] == "Bearer"

        async def mint():
            result = await client.post(origin + "/api/eval/token", json=PROFILE)
            result.raise_for_status()
            return result.json()["token"]

        first, second = await asyncio.gather(mint(), mint())
        bad_origin = await client.post(
            url, headers={"Authorization": f"Bearer {first}", "Origin": "https://invalid.example"},
            json={},
        )
        assert bad_origin.status_code == 403

    async with mcp_session(url, first) as session, mcp_session(url, second) as other:
        tools = (await session.list_tools()).tools
        assert {tool.name for tool in tools} == TOOLS
        assert all(tool.inputSchema and tool.outputSchema for tool in tools)
        print("Bearer enforcement, Origin validation, and all eight schemas passed.", flush=True)

        results = await call(session, "search_restaurants", {"q": "Chaat Hub 1", "veg": True})
        assert results["restaurants"]
        menu = await call(session, "get_menu", {"restaurant_id": "R001"})
        assert menu["restaurant"]["id"] == "R001" and len(menu["dishes"]) == 25
        assert "description" not in menu["restaurant"]
        assert all("description" not in row["restaurant"] for row in results["restaurants"])

        await call(session, "add_to_cart", {"dish_id": "D0003"}, error=True)
        empty = await call(session, "view_cart")
        assert not empty["items"]
        await call(session, "add_to_cart", {"dish_id": "D0001"})
        cart = await call(session, "add_to_cart", {"dish_id": "D0001"})
        assert cart["items"][0]["quantity"] == 2
        changed = await call(session, "add_to_cart", {"dish_id": "D0001", "quantity": 1, "replace": True})
        assert changed["items"][0]["quantity"] == 1
        assert not (await call(other, "view_cart"))["items"]
        await call(session, "place_order", error=True)
        preview = await call(session, "preview_order")
        confirm = {"confirmation_id": preview["confirmation_id"]}
        await call(other, "place_order", confirm, error=True)
        order = await call(session, "place_order", confirm)
        assert order["status"] == "PLACED"
        order_args = {"order_id": order["order_id"]}
        await call(other, "track_order", order_args, error=True)
        assert (await call(session, "track_order", order_args))["order_id"] == order["order_id"]
        assert (await call(session, "cancel_order", order_args))["status"] == "CANCELLED"
        await call(session, "place_order", confirm, error=True)
    print("All eight tools, typed results, user isolation, and preview replay protection passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("origin", help="Base URL of the running app, without /mcp")
    asyncio.run(check(parser.parse_args().origin.rstrip("/")))
