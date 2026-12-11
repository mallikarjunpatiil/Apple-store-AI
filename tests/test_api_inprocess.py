import json

import httpx
import pytest

from backend.app.main import app
from backend.app.mcp.client import MCPClientBridge
from main import app as root_app


def test_root_main_exposes_fastapi_app():
    assert root_app is app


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
