# Architecture & Technical Deep-Dive

This document explains how **Apple Store AI** works under the hood, how all containers and modules fit together, and how requests flow from the browser to PostgreSQL and Google Gemini.

> Looking for installation steps? See the main [README.md](../README.md).

---

## 1. High-Level Design (HLD)

The application runs as **4 isolated Docker containers** orchestrated by `docker-compose.yml`:

1. **Frontend (`shopping_bot_frontend`)**: A React + Tailwind CSS single-page app built with Vite and served by Nginx on port `3000`. Nginx also proxies `/api/*` requests to the backend with SSE buffering disabled so AI thinking tokens stream in real time.
2. **Backend (`shopping_bot_backend`)**: A FastAPI application on port `8000` handling user authentication, direct storefront REST APIs, chat context management, guardrails, and the OpenAI SDK streaming loop.
3. **MCP Server (`shopping_bot_mcp`)**: A standalone Python `FastMCP` server on port `8001` exposing 8 database tools over Server-Sent Events (SSE).
4. **Database (`shopping_bot_postgres`)**: PostgreSQL 16 on port `5432` storing users, the static 24-product Apple catalog, carts, orders, and chat sessions/messages.

> Source diagram: [`docs/diagrams/hld.mmd`](diagrams/hld.mmd)

```mermaid
flowchart TB
    User["User Browser\n(http://localhost:3000)"]

    subgraph Docker["Docker Compose Network"]
        Frontend["Frontend Container\nReact + Vite + Tailwind + Nginx\nPort 3000 -> 80"]
        Backend["Backend Container\nFastAPI + OpenAI SDK + Auth\nPort 8000"]
        MCP["MCP Server Container\nFastMCP (SSE JSON-RPC)\nPort 8001"]
        Postgres[("PostgreSQL 16 Container\nUsers, Catalog, Carts, Orders, Chats\nPort 5432")]
    end

    Gemini["Google AI Studio API\n(Gemini OpenAI-Compatible Endpoint)"]

    User <-->|"HTTP / SSE"| Frontend
    Frontend <-->|"/api/* Reverse Proxy"| Backend
    Backend <-->|"OpenAI SDK (stream=True)"| Gemini
    Backend <-->|"MCP Client Bridge (SSE)"| MCP
    Backend <-->|"Async SQLAlchemy (Direct REST & Auth)"| Postgres
    MCP <-->|"Async SQLAlchemy (Tool Execution)"| Postgres
```

---

## 2. Storefront Flow vs. On-Demand AI Flow

A key design decision in this project is **decoupling normal storefront clicks from AI chat**:
- Clicking **+ Add to Cart**, changing quantities, or clicking **Place Order** in the main storefront calls fast REST endpoints (`/api/users/{id}/cart/...`, `/api/users/{id}/orders`). It never wastes LLM tokens or clutters your chat history.
- The **Apple Store Specialist** on the right side is purely **on-demand**. When you ask it to search, compare, or place an order, it reads the latest PostgreSQL state via MCP and updates the UI automatically afterward.

> Source diagram: [`docs/diagrams/flow_store_vs_chat.mmd`](diagrams/flow_store_vs_chat.mmd)

```mermaid
flowchart LR
    Start([User Opens Apple Store]) --> AuthCheck{Has Valid\nBearer Token?}
    AuthCheck -- No --> AuthScreen[Login or Create Account]
    AuthScreen --> Storefront
    AuthCheck -- Yes --> Storefront[Main Apple Storefront]

    subgraph DirectUI["Left/Center: Direct Storefront UI (No LLM Call)"]
        Browse[Browse & Filter 24 Apple Products]
        AddUI[Click '+ Add to Cart'] --> RestCart[POST /api/users/id/cart/items]
        CartUI[Adjust Qty / Click 'Place Order'] --> RestOrder[POST /api/users/id/orders\nSELECT FOR UPDATE]
        RestCart --> DB[(PostgreSQL)]
        RestOrder --> DB
    end

    subgraph ChatUI["Right Panel: On-Demand AI Specialist"]
        Ask[Ask Question or Request Action] --> Stream["POST /api/chat/stream"]
        Stream --> Think[Stream Live Thinking & MCP Steps]
        Think --> Confirm{High-Impact Action?\ncreate_order / cancel_order}
        Confirm -- "confirm=false" --> AskUser[Ask User to Confirm]
        Confirm -- "confirm=true" --> ExecuteMCP[Execute MCP Tool in DB]
        ExecuteMCP --> DB
        ExecuteMCP --> RefreshUI[Auto-Refresh Cart, Orders & Stock in UI]
    end

    Storefront --> DirectUI
    Storefront --> ChatUI
```

---

## 3. Low-Level Design (LLD)

> Source diagram: [`docs/diagrams/lld.mmd`](diagrams/lld.mmd)

```mermaid
classDiagram
    class AuthRouter {
        +POST /api/auth/register
        +POST /api/auth/login
        +GET /api/auth/me
    }

    class UsersRouter {
        +GET /api/users/:id/cart
        +POST /api/users/:id/cart/items
        +PATCH /api/users/:id/cart/items/:pid
        +GET /api/users/:id/orders
        +POST /api/users/:id/orders
    }

    class ChatRouter {
        +POST /api/chat
        +POST /api/chat/stream
        +GET /api/chat/sessions
        +POST /api/chat/sessions
        +GET /api/chat/sessions/:id/messages
    }

    class Guardrails {
        +validate_user_input(msg)
        +validate_tool_call(name, args, uid)
        +sanitize_output(text)
    }

    class ContextManager {
        +build_system_prompt(db, user, session)
        +get_windowed_messages(db, session_id)
        +maybe_summarize_old_turns(db, client, session)
    }

    class Orchestrator {
        +run_chat_turn_stream(db, user, session, msg)
        +run_chat_turn(db, user, session, msg)
        -_prepare_messages_for_model(msgs, strip_extra)
        -_summarize_tool_result(raw)
    }

    class MCPClientBridge {
        +get_openai_tools()
        +call_tool(name, args, user_id)
        -_convert_mcp_tool_to_openai(tool)
    }

    class FastMCPServer {
        +search_products(query, category, max_price, sort_by, limit)
        +get_product_details(product_id_or_sku)
        +view_cart(user_id)
        +add_to_cart(user_id, product_id_or_sku, quantity)
        +update_cart_item(user_id, product_id_or_sku, quantity)
        +create_order(user_id, shipping_address, payment_method, confirm)
        +get_order_history(user_id, limit)
        +cancel_order(user_id, order_number, reason, confirm)
    }

    ChatRouter --> Orchestrator
    Orchestrator --> Guardrails
    Orchestrator --> ContextManager
    Orchestrator --> MCPClientBridge
    MCPClientBridge --> FastMCPServer
```

---

## 4. Chat Request Sequence (End-to-End)

Here is what happens step-by-step when a user sends a message like *"Place an order for my cart"*:

> Source diagram: [`docs/diagrams/sequence_chat.mmd`](diagrams/sequence_chat.mmd)

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant UI as React Frontend
    participant API as FastAPI Backend
    participant Guard as Guardrails & Context
    participant LLM as Gemini (OpenAI SDK)
    participant MCP as FastMCP Server
    participant DB as PostgreSQL

    User->>UI: Type "Place an order for my cart"
    UI->>API: POST /api/chat/stream (Bearer Token)
    API->>DB: Verify token & load User + ChatSession
    API->>Guard: validate_user_input()
    Guard-->>API: Allowed
    API->>DB: Save user ChatMessage
    API->>Guard: build_system_prompt() + get_windowed_messages()
    API->>MCP: List available tools (SSE)
    MCP-->>API: 8 MCP tools (user_id stripped from LLM schema)

    API->>LLM: chat.completions.create(stream=True, include_thoughts=True)
    LLM-->>API: Stream thought_delta ("Checking cart...")
    API-->>UI: SSE event: thought_delta
    LLM-->>API: Tool call: create_order(confirm=false)

    API->>Guard: validate_tool_call(create_order)
    API->>MCP: call_tool("create_order", user_id=auth_user, confirm=false)
    MCP->>DB: Read active cart & default shipping address
    MCP-->>API: status: confirmation_required + order_preview
    API-->>UI: SSE event: step (tool_call & tool_result)

    API->>LLM: Send tool result back to model
    LLM-->>API: Stream content_delta ("Please confirm your order...")
    API->>DB: Save assistant message + thinking_steps
    API-->>UI: SSE event: final (reply + thinking_steps)
    UI->>API: Refresh cart, orders, and catalog
```

---

## 5. Core Subsystems Explained

### A. OpenAI SDK + Google AI Studio (Gemini)
- The backend uses the official `openai` Python SDK (`AsyncOpenAI`), pointed at Google's OpenAI-compatible URL (`https://generativelanguage.googleapis.com/v1beta/openai/`).
- `backend/app/agent/orchestrator.py` passes `thinking_config` (`include_thoughts: True`) and `stream=True`, parsing `<thought>...</thought>` and `extra_content` chunks into live `thought_delta` and `content_delta` SSE events.
- If the primary model (`gemini-flash-lite-latest`) hits a transient `429` or `5xx`, the orchestrator automatically falls back through `LLM_FALLBACK_MODELS` (`gemini-3-flash-preview`, `gemini-3.8-flash`).

### B. Model Context Protocol (MCP) Bridge
- The LLM never writes raw SQL. Instead, all catalog, cart, and order operations live in `mcp_server/server.py` using `FastMCP`.
- `MCPClientBridge` (`backend/app/mcp/client.py`) fetches the tool schemas over SSE and **removes `user_id`** from the schema shown to the LLM. When the LLM calls a tool, the backend injects the authenticated `user_id` from the verified Bearer token.

### C. Session & Context Management
- **Sliding Window**: `get_windowed_messages` (`backend/app/agent/context_manager.py`) keeps the most recent turns within `MAX_HISTORY_MESSAGES` and `MAX_CONTEXT_TOKENS`, always advancing the start of the window to a `'user'` turn to satisfy Gemini's strict turn-ordering rules.
- **Rolling Summarization**: When a conversation grows beyond `2 * MAX_HISTORY_MESSAGES`, older turns are summarized into `chat_sessions.summary`.
- **Dynamic System Prompt**: Every turn injects the user's name, email, active cart items/subtotal, and recent orders into the system prompt.

### D. Security, Auth & Guardrails
- **Authentication**: Passwords are salted and hashed with PBKDF2-HMAC-SHA256 (120,000 iterations). Sessions use HMAC-SHA256 signed Bearer tokens (`backend/app/auth.py`).
- **Input & Output Guardrails**: `backend/app/agent/guardrails.py` blocks prompt-injection / SQL-drop patterns, enforces quantity bounds (`1..50`), prevents cross-user `user_id` access (`403 Forbidden`), and redacts accidental API keys or card numbers.
- **Database Concurrency**: Order placement uses `SELECT ... FOR UPDATE` row-level locking on `products` so concurrent checkouts cannot oversell stock.

---

## 6. Static Apple Store Catalog

Every fresh clone automatically seeds **24 Apple products** across **6 categories** in `shared/db/seed.py`:
- **iPhone**: iPhone 16 Pro Max, iPhone 16 Pro, iPhone 16, iPhone 15 Pro, iPhone 15
- **Mac**: MacBook Pro 16" (M4 Max), MacBook Pro 14" (M4), MacBook Air 15" (M3), MacBook Air 13" (M3), iMac 24" (M4), Mac mini (M4)
- **iPad**: iPad Pro 13" (M4), iPad Air 11" (M2), iPad mini (A17 Pro)
- **Apple Watch**: Apple Watch Ultra 2, Apple Watch Series 10, Apple Watch SE (2nd Gen)
- **AirPods & Audio**: AirPods Pro (2nd Gen, USB-C), AirPods Max (USB-C), AirPods 4 (ANC), HomePod (2nd Gen)
- **Accessories**: Apple Pencil Pro, Magic Keyboard for iPad Pro 13" (M4), MagSafe Charger (25W)

---

## 7. API Endpoints Reference

| Method | Endpoint | Auth | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/health` | Public | Health check & active LLM model |
| `POST` | `/api/auth/register` | Public | Create a new user account in PostgreSQL |
| `POST` | `/api/auth/login` | Public | Sign in and receive Bearer token |
| `GET` | `/api/auth/me` | Bearer | Get currently authenticated user |
| `GET` | `/api/products` | Public | List active Apple Store products |
| `GET` | `/api/users/{id}/cart` | Bearer | Get active cart items & subtotal |
| `POST` | `/api/users/{id}/cart/items` | Bearer | Add item directly from UI |
| `PATCH` | `/api/users/{id}/cart/items/{pid}` | Bearer | Update quantity or remove item |
| `GET` | `/api/users/{id}/orders` | Bearer | List user's order history |
| `POST` | `/api/users/{id}/orders` | Bearer | Place order directly from UI |
| `POST` | `/api/chat/stream` | Bearer | Stream live thinking, MCP steps, and reply (SSE) |
| `GET` | `/api/chat/sessions` | Bearer | List user's chat sessions |
| `POST` | `/api/chat/sessions` | Bearer | Create a new chat session |
| `GET` | `/api/chat/sessions/{id}/messages` | Bearer | Load messages & persisted `thinking_steps` |
