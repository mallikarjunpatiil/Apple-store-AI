from types import SimpleNamespace

from backend.app.agent.orchestrator import (
    _prepare_messages_for_model,
    _summarize_tool_result,
)
from backend.app.mcp.client import MCPClientBridge


def test_mcp_bridge_strips_user_id_from_llm_schema():
    bridge = MCPClientBridge("http://localhost:8001/sse")
    fake_tool = SimpleNamespace(
        name="add_to_cart",
        description="Add item to cart",
        inputSchema={
            "type": "object",
            "properties": {
                "user_id": {"type": "string"},
                "product_id_or_sku": {"type": "string"},
                "quantity": {"type": "integer"},
            },
            "required": ["user_id", "product_id_or_sku"],
        },
    )

    converted = bridge._convert_mcp_tool_to_openai(fake_tool)
    params = converted["function"]["parameters"]
    assert "user_id" not in params["properties"]
    assert "user_id" not in params["required"]
    assert "product_id_or_sku" in params["properties"]
    assert "add_to_cart" in bridge._tool_requires_user_id


def test_prepare_messages_for_model_handles_extra_content():
    msgs = [
        {
            "role": "assistant",
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": "view_cart", "arguments": "{}"},
                    "extra_content": {"google": {"thought_signature": "abc"}},
                }
            ],
        }
    ]
    kept = _prepare_messages_for_model(msgs, strip_extra=False)
    assert "extra_content" in kept[0]["tool_calls"][0]

    stripped = _prepare_messages_for_model(msgs, strip_extra=True)
    assert "extra_content" not in stripped[0]["tool_calls"][0]


def test_summarize_tool_result_formats_known_payloads():
    assert _summarize_tool_result('{"count": 3, "products": []}') == "Found 3 matching product(s)."
    assert _summarize_tool_result('{"items": [], "item_count": 2, "subtotal": 99.5}') == "Cart has 2 item(s) ($99.50)."
    assert _summarize_tool_result('{"error": "Out of stock"}') == "Error: Out of stock"
