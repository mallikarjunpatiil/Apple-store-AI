from decimal import Decimal
import json
import logging
import uuid
from typing import Any, AsyncGenerator

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from .context_manager import (
    build_system_prompt,
    estimate_tokens,
    get_windowed_messages,
    maybe_summarize_old_turns,
)
from .guardrails import (
    sanitize_output,
    validate_tool_call,
    validate_user_input,
)
from ..config import settings
from ..db.models import Cart, CartItem, ChatMessage, ChatSession, User
from ..mcp.client import mcp_bridge

logger = logging.getLogger(__name__)

MAX_TOOL_ITERATIONS = 6


async def _load_user_cart_snapshot(db: AsyncSession, user_id: uuid.UUID) -> dict[str, Any]:
    """Return the user's active cart snapshot in the same schema as GET /api/users/{id}/cart."""
    cart = await db.scalar(
        select(Cart)
        .options(selectinload(Cart.items).selectinload(CartItem.product))
        .where(Cart.user_id == user_id, Cart.status == "active")
    )
    if not cart:
        return {"items": [], "subtotal": 0.0, "item_count": 0}

    items: list[dict[str, Any]] = []
    subtotal = Decimal("0.00")
    for item in cart.items:
        line_total = item.unit_price * item.quantity
        subtotal += line_total
        items.append(
            {
                "id": str(item.id),
                "product_id": str(item.product_id),
                "sku": item.product.sku,
                "name": item.product.name,
                "image_url": item.product.image_url,
                "quantity": item.quantity,
                "unit_price": float(item.unit_price),
                "line_total": float(line_total),
            }
        )
    return {
        "cart_id": str(cart.id),
        "items": items,
        "subtotal": float(subtotal),
        "item_count": sum(i["quantity"] for i in items),
    }


def get_openai_client() -> AsyncOpenAI:
    """Create an AsyncOpenAI client configured for Google AI Studio (Gemini)."""
    return AsyncOpenAI(
        api_key=settings.GEMINI_API_KEY,
        base_url=settings.OPENAI_BASE_URL,
        max_retries=0,
        timeout=15.0,
    )


def _summarize_tool_result(raw_output: str) -> str:
    """Create a concise human-readable summary of an MCP tool response."""
    try:
        data = json.loads(raw_output)
        if isinstance(data, dict):
            if "error" in data:
                return f"Error: {data['error']}"
            if "count" in data and "products" in data:
                return f"Found {data['count']} matching product(s)."
            if "count" in data and "orders" in data:
                return f"Retrieved {data['count']} order(s)."
            if "items" in data and "subtotal" in data:
                return f"Cart has {data.get('item_count', 0)} item(s) (${data['subtotal']:.2f})."
            if "status" in data:
                return f"Status: {data['status']}"
    except Exception:
        pass
    return raw_output[:140] + ("..." if len(raw_output) > 140 else "")


def _prepare_messages_for_model(
    messages: list[dict[str, Any]], strip_extra: bool = False
) -> list[dict[str, Any]]:
    """Optionally strip extra_content from tool_calls if a fallback model rejects it."""
    if not strip_extra:
        return messages
    cleaned: list[dict[str, Any]] = []
    for msg in messages:
        if msg.get("role") == "assistant" and msg.get("tool_calls"):
            cleaned_tcs = [
                {k: v for k, v in tc.items() if k != "extra_content"}
                for tc in msg["tool_calls"]
            ]
            cleaned.append({**msg, "tool_calls": cleaned_tcs})
        else:
            cleaned.append(msg)
    return cleaned


async def run_chat_turn_stream(
    db: AsyncSession,
    user: User,
    chat_session: ChatSession,
    user_message: str,
    client_history: list[dict[str, Any]] | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    """Stream real-time LLM thinking tokens, MCP tool calls, and answer tokens."""
    thinking_steps: list[dict[str, Any]] = []

    def add_step(kind: str, title: str, detail: str = "") -> dict[str, Any]:
        step = {"kind": kind, "title": title, "detail": detail}
        thinking_steps.append(step)
        return {"type": "step", "step": step}

    # 1. Input Guardrail
    input_check = validate_user_input(user_message)
    if not input_check.allowed:
        yield {
            "type": "final",
            "data": {
                "reply": input_check.reason,
                "session_id": str(chat_session.id),
                "tools_used": [],
                "thinking_steps": thinking_steps,
                "blocked": True,
            },
        }
        return

    if not settings.GEMINI_API_KEY:
        yield {
            "type": "final",
            "data": {
                "reply": "Server configuration error: `GEMINI_API_KEY` is not set.",
                "session_id": str(chat_session.id),
                "tools_used": [],
                "thinking_steps": thinking_steps,
                "blocked": True,
            },
        }
        return

    # 2. Persist user message
    db.add(
        ChatMessage(
            session_id=chat_session.id,
            role="user",
            content=user_message.strip(),
            token_count=estimate_tokens(user_message),
        )
    )
    if chat_session.title == "New Shopping Session":
        chat_session.title = user_message.strip()[:60]
    await db.commit()

    # 3. Build context & fetch MCP tools
    system_prompt = await build_system_prompt(db, user, chat_session)
    history = await get_windowed_messages(db, chat_session.id)
    if len(history) <= 1 and client_history:
        prior = [
            {"role": m["role"], "content": str(m["content"])}
            for m in client_history[-10:]
            if isinstance(m, dict)
            and m.get("role") in ("user", "assistant")
            and m.get("content")
        ]
        while prior and prior[0]["role"] != "user":
            prior = prior[1:]
        if prior:
            history = prior + history
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": system_prompt},
        *history,
    ]
    tools = await mcp_bridge.get_openai_tools()

    client = get_openai_client()
    tools_used: list[str] = []
    candidate_models = [settings.LLM_MODEL] + [
        m for m in settings.LLM_FALLBACK_MODELS if m != settings.LLM_MODEL
    ]

    # 4. Streaming Agentic Loop
    final_reply = ""
    for _ in range(MAX_TOOL_ITERATIONS):
        stream_success = False
        last_error: Exception | None = None
        iteration_thought = ""
        iteration_content = ""
        tool_calls_acc: dict[int, dict[str, Any]] = {}
        id_to_slot: dict[str, int] = {}
        index_to_slot: dict[int, int] = {}

        for model_name in candidate_models:
            iteration_thought = ""
            iteration_content = ""
            tool_calls_acc = {}
            id_to_slot = {}
            index_to_slot = {}
            in_thought = False
            try:
                req_messages = _prepare_messages_for_model(messages, strip_extra=False)
                stream = await client.chat.completions.create(
                    model=model_name,
                    messages=req_messages,
                    tools=tools if tools else None,
                    tool_choice="auto" if tools else None,
                    temperature=0.3,
                    stream=True,
                    extra_body={
                        "extra_body": {
                            "google": {
                                "thinking_config": {
                                    "include_thoughts": True,
                                    "thinking_budget": 1024,
                                }
                            }
                        }
                    },
                )

                async for chunk in stream:
                    if not chunk.choices:
                        continue
                    delta = chunk.choices[0].delta
                    delta_dict = delta.model_dump(exclude_none=True)

                    # Accumulate tool calls if present (key by id when provided, since Gemini may reuse index=0 for parallel calls)
                    if delta.tool_calls:
                        for tc_delta in delta.tool_calls:
                            idx = tc_delta.index if tc_delta.index is not None else 0
                            if tc_delta.id:
                                if tc_delta.id in id_to_slot:
                                    slot = id_to_slot[tc_delta.id]
                                else:
                                    slot = len(tool_calls_acc)
                                    id_to_slot[tc_delta.id] = slot
                                    tool_calls_acc[slot] = {
                                        "id": tc_delta.id,
                                        "type": "function",
                                        "function": {"name": "", "arguments": ""},
                                    }
                                index_to_slot[idx] = slot
                            else:
                                if idx not in index_to_slot:
                                    slot = len(tool_calls_acc)
                                    index_to_slot[idx] = slot
                                    tool_calls_acc[slot] = {
                                        "id": f"call_{uuid.uuid4().hex[:8]}",
                                        "type": "function",
                                        "function": {"name": "", "arguments": ""},
                                    }
                                slot = index_to_slot[idx]

                            if tc_delta.function:
                                if tc_delta.function.name:
                                    tool_calls_acc[slot]["function"]["name"] += tc_delta.function.name
                                if tc_delta.function.arguments:
                                    tool_calls_acc[slot]["function"]["arguments"] += tc_delta.function.arguments
                            # Preserve Gemini extra_content (thought_signature) if sent on delta
                            raw_tc_list = delta_dict.get("tool_calls", [])
                            for raw_tc in raw_tc_list:
                                if raw_tc.get("index", 0) == idx and "extra_content" in raw_tc:
                                    tool_calls_acc[slot]["extra_content"] = raw_tc["extra_content"]

                    # Stream thought & content tokens
                    raw_text = delta.content or ""
                    if not raw_text:
                        continue

                    is_google_thought = bool(
                        delta_dict.get("extra_content", {}).get("google", {}).get("thought")
                    )

                    # Handle <thought>...</thought> tags that Gemini embeds in OpenAI stream chunks
                    remaining = raw_text
                    while remaining:
                        if "<thought>" in remaining:
                            before, after = remaining.split("<thought>", 1)
                            if before:
                                if in_thought or is_google_thought:
                                    iteration_thought += before
                                    yield {"type": "thought_delta", "delta": before}
                                else:
                                    iteration_content += before
                                    yield {"type": "content_delta", "delta": before}
                            in_thought = True
                            remaining = after
                        elif "</thought>" in remaining:
                            thought_part, after = remaining.split("</thought>", 1)
                            if thought_part:
                                iteration_thought += thought_part
                                yield {"type": "thought_delta", "delta": thought_part}
                            in_thought = False
                            remaining = after
                        else:
                            if in_thought or is_google_thought:
                                iteration_thought += remaining
                                yield {"type": "thought_delta", "delta": remaining}
                            else:
                                iteration_content += remaining
                                yield {"type": "content_delta", "delta": remaining}
                            remaining = ""

                stream_success = True
                break
            except (APIStatusError, APITimeoutError, APIConnectionError) as exc:
                last_error = exc
                logger.warning("LLM stream error on model %s: %s", model_name, exc)
                continue

        if not stream_success:
            yield {
                "type": "final",
                "data": {
                    "reply": f"The AI service is temporarily unavailable ({last_error}). Please try again in a moment.",
                    "session_id": str(chat_session.id),
                    "session_title": chat_session.title,
                    "tools_used": list(dict.fromkeys(tools_used)),
                    "thinking_steps": thinking_steps,
                    "blocked": True,
                },
            }
            return

        if iteration_thought.strip():
            thinking_steps.append(
                {
                    "kind": "thought",
                    "title": "Model Thinking",
                    "detail": iteration_thought.strip(),
                }
            )

        ordered_tool_calls = [tool_calls_acc[i] for i in sorted(tool_calls_acc.keys())]
        if not ordered_tool_calls:
            final_reply = sanitize_output(iteration_content)
            db.add(
                ChatMessage(
                    session_id=chat_session.id,
                    role="assistant",
                    content=final_reply,
                    thinking_steps=thinking_steps,
                    token_count=estimate_tokens(final_reply),
                )
            )
            await db.commit()
            break

        # Persist assistant tool_call turn
        assistant_msg_dict: dict[str, Any] = {
            "role": "assistant",
            "tool_calls": ordered_tool_calls,
        }
        if iteration_content:
            assistant_msg_dict["content"] = iteration_content

        db.add(
            ChatMessage(
                session_id=chat_session.id,
                role="assistant",
                content=iteration_content or None,
                tool_calls=ordered_tool_calls,
                token_count=estimate_tokens(iteration_content),
            )
        )
        messages.append(assistant_msg_dict)

        for tc in ordered_tool_calls:
            tool_name = tc["function"]["name"]
            tools_used.append(tool_name)
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}

            if tool_name in ("add_to_cart", "update_cart_item") and "quantity" in args:
                qty_val = args["quantity"]
                if isinstance(qty_val, float) and qty_val.is_integer():
                    args["quantity"] = int(qty_val)

            yield add_step(
                "tool_call",
                f"Calling mcp:{tool_name}",
                f"Arguments: {json.dumps(args)}" if args else "No arguments",
            )

            tool_check = validate_tool_call(tool_name, args, str(user.id))
            if not tool_check.allowed:
                tool_output = json.dumps({"error": tool_check.reason})
            else:
                try:
                    tool_output = await mcp_bridge.call_tool(
                        tool_name, args, user_id=str(user.id)
                    )
                except Exception as exc:
                    logger.exception("MCP tool %s failed", tool_name)
                    tool_output = json.dumps({"error": f"Tool execution failed: {exc}"})

            if tool_name in ("add_to_cart", "update_cart_item") and "quantity" in args:
                qty_val = args["quantity"]
                if isinstance(qty_val, float) and qty_val.is_integer():
                    args["quantity"] = int(qty_val)

            yield add_step(
                "tool_result",
                f"Result from mcp:{tool_name}",
                _summarize_tool_result(tool_output),
            )

            db.add(
                ChatMessage(
                    session_id=chat_session.id,
                    role="tool",
                    content=tool_output,
                    tool_call_id=tc["id"],
                    tool_name=tool_name,
                    token_count=estimate_tokens(tool_output),
                )
            )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc["id"],
                    "content": tool_output,
                }
            )
        await db.commit()
    else:
        final_reply = "I reached the maximum number of steps for this request. Could you please rephrase or break it down?"
        db.add(
            ChatMessage(
                session_id=chat_session.id,
                role="assistant",
                content=final_reply,
                thinking_steps=thinking_steps,
                token_count=estimate_tokens(final_reply),
            )
        )
        await db.commit()

    await maybe_summarize_old_turns(db, client, chat_session)

    cart_snapshot = await _load_user_cart_snapshot(db, user.id)
    yield {
        "type": "final",
        "data": {
            "reply": final_reply,
            "session_id": str(chat_session.id),
            "session_title": chat_session.title,
            "tools_used": list(dict.fromkeys(tools_used)),
            "thinking_steps": thinking_steps,
            "cart": cart_snapshot,
            "blocked": False,
        },
    }


async def run_chat_turn(
    db: AsyncSession,
    user: User,
    chat_session: ChatSession,
    user_message: str,
    client_history: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute a full conversational turn and return the final payload."""
    final_data: dict[str, Any] = {}
    async for event in run_chat_turn_stream(
        db, user, chat_session, user_message, client_history=client_history
    ):
        if event["type"] == "final":
            final_data = event["data"]
    return final_data


async def get_or_create_session(
    db: AsyncSession, user_id: uuid.UUID, session_id: uuid.UUID | None = None
) -> ChatSession:
    """Fetch an existing session belonging to the user or create a new one."""
    if session_id:
        existing = await db.scalar(
            select(ChatSession).where(
                ChatSession.id == session_id, ChatSession.user_id == user_id
            )
        )
        if existing:
            return existing

    new_session = ChatSession(user_id=user_id, title="New Shopping Session")
    db.add(new_session)
    await db.commit()
    await db.refresh(new_session)
    return new_session
