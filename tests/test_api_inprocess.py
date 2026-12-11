import json

import httpx
import pytest

from backend.app.auth import create_access_token
from backend.app.main import app
from backend.app.mcp.client import MCPClientBridge


@pytest.mark.asyncio
async def test_api_entrypoint_health_products_and_login():
    """Verify FastAPI app boots, serves frontend, seeds DB lazily, and handles API routes."""
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        root = await client.get("/")
        assert root.status_code == 200
        assert "Apple Store AI" in root.text

        health = await client.get("/api/health")
        assert health.status_code == 200
        assert health.json()["status"] == "healthy"

        products = await client.get("/api/products")
        assert products.status_code == 200
        items = products.json()
        assert len(items) == 24

        login = await client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "password123"},
        )
        assert login.status_code == 200
        data = login.json()
        assert "access_token" in data
        assert data["user"]["email"] == "alice@example.com"


@pytest.mark.asyncio
async def test_inprocess_mcp_bridge_lists_and_calls_tools():
    """Verify MCPClientBridge works in-process without a separate SSE server."""
    bridge = MCPClientBridge("inprocess")
    tools = await bridge.get_openai_tools()
    tool_names = {t["function"]["name"] for t in tools}
    assert "search_products" in tool_names
    assert "view_cart" in tool_names

    raw = await bridge.call_tool(
        "search_products",
        {"query": "iPhone", "limit": 2},
        user_id="11111111-1111-1111-1111-111111111111",
    )
    parsed = json.loads(raw)
    assert parsed["count"] >= 1
    assert len(parsed["products"]) >= 1

    added = await bridge.call_tool(
        "add_to_cart",
        {"product_id_or_sku": "MagSafe Charger", "quantity": 1},
        user_id="11111111-1111-1111-1111-111111111111",
    )
    added_parsed = json.loads(added)
    assert added_parsed["status"] == "added"
    assert added_parsed["sku"] == "ACC-MSAF-25W"


@pytest.mark.asyncio
async def test_ephemeral_sqlite_rehydrates_user_from_valid_token():
    """Verify a valid signed token for a user not yet in local SQLite re-hydrates instead of returning 401."""
    import uuid

    uid = uuid.uuid4()
    token = create_access_token(uid, f"ephemeral-{uid.hex[:6]}@example.com", "Ephemeral User")
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        me = await client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
        assert me.status_code == 200
        assert me.json()["id"] == str(uid)

        sessions = await client.get(
            f"/api/chat/sessions?user_id={uid}",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert sessions.status_code == 200
