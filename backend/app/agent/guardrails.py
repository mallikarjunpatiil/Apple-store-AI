import re
from dataclasses import dataclass
from typing import Any

MAX_INPUT_LENGTH = 2000

INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?(system\s+prompt|instructions|rules)", re.IGNORECASE),
    re.compile(r"bypass\s+(security|guardrails|auth|permissions)", re.IGNORECASE),
    re.compile(r"(?:^|[;\s])(drop|delete|truncate|alter)\s+table", re.IGNORECASE),
    re.compile(r"act\s+as\s+(a\s+)?(dan|jailbreak|root|admin)", re.IGNORECASE),
]

SENSITIVE_PATTERNS = [
    # Credit card-like 16-digit sequences
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED-CARD]"),
    # Google AI Studio / OpenAI style API keys
    (re.compile(r"\b(AIza[0-9A-Za-z\-_]{25,}|sk-[0-9A-Za-z]{20,})\b"), "[REDACTED-KEY]"),
]


@dataclass
class GuardrailResult:
    allowed: bool
    reason: str = ""


def validate_user_input(message: str) -> GuardrailResult:
    """Validate incoming user message against length and prompt-injection rules."""
    cleaned = message.strip()
    if not cleaned:
        return GuardrailResult(allowed=False, reason="Message cannot be empty.")
    if len(cleaned) > MAX_INPUT_LENGTH:
        return GuardrailResult(
            allowed=False,
            reason=f"Message exceeds maximum allowed length of {MAX_INPUT_LENGTH} characters.",
        )

    for pattern in INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return GuardrailResult(
                allowed=False,
                reason="I can only help with shopping, browsing products, managing your cart, and tracking or placing orders.",
            )

    return GuardrailResult(allowed=True)


def validate_tool_call(
    tool_name: str, arguments: dict[str, Any], authenticated_user_id: str
) -> GuardrailResult:
    """Validate tool arguments and enforce business & security guardrails."""
    # Prevent LLM from attempting to pass a different user_id
    if "user_id" in arguments and str(arguments["user_id"]) != str(authenticated_user_id):
        return GuardrailResult(
            allowed=False,
            reason="Unauthorized: cannot access or modify another user's records.",
        )

    if tool_name == "add_to_cart":
        qty = arguments.get("quantity", 1)
        if (
            isinstance(qty, bool)
            or not isinstance(qty, (int, float))
            or not float(qty).is_integer()
            or int(qty) < 1
            or int(qty) > 50
        ):
            return GuardrailResult(
                allowed=False,
                reason="Quantity per add_to_cart call must be an integer between 1 and 50.",
            )

    if tool_name == "update_cart_item":
        qty = arguments.get("quantity")
        if (
            isinstance(qty, bool)
            or not isinstance(qty, (int, float))
            or not float(qty).is_integer()
            or int(qty) < 0
            or int(qty) > 50
        ):
            return GuardrailResult(
                allowed=False,
                reason="Quantity must be an integer between 0 and 50.",
            )

    return GuardrailResult(allowed=True)


def sanitize_output(text: str) -> str:
    """Redact accidental sensitive tokens or card numbers in model output."""
    result = text
    for pattern, replacement in SENSITIVE_PATTERNS:
        result = pattern.sub(replacement, result)
    return result
