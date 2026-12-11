# Apple Store AI — Shopping Bot

A full-stack **Apple Store** web application with an integrated **AI Shopping Specialist** built using **FastAPI**, **React + Tailwind CSS**, **PostgreSQL**, **Model Context Protocol (MCP)**, and the **OpenAI SDK** (connected to **Google Gemini** via Google AI Studio), all running inside **Docker**.

- **Main Storefront (Left)**: Browse 24 Apple products (iPhone, Mac, iPad, Apple Watch, AirPods & Audio, Accessories), filter by category, manage your cart, and place orders directly.
- **AI Specialist (Right)**: Chat on-demand to search/compare products, check your cart, or place/track orders using live database records, complete with **real-time streamed LLM thinking**.

---

## Prerequisites

Before running this project on your machine, make sure you have:

1. **Git** — [Install Git](https://git-scm.com/downloads)
2. **Docker & Docker Compose**:
   - **macOS / Windows**: Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and make sure it is running.
   - **Linux**: Install [Docker Engine](https://docs.docker.com/engine/install/) and the Compose plugin (`docker compose version`).
3. **Google AI Studio API Key** (free tier works):
   - Go to [Google AI Studio](https://aistudio.google.com/apikey)
   - Sign in with your Google account and click **Create API Key**.

---

## How to Install & Run Locally

Follow these steps after cloning the repository on any local machine:

### Step 1: Clone the Repository
```bash
git clone <your-repo-url>
cd "Shopping Bot"
```

### Step 2: Create Your `.env` File
Copy the example environment file:
```bash
cp .env.example .env
```
Open `.env` in any text editor and paste your Google AI Studio API key:
```env
GEMINI_API_KEY=paste_your_google_ai_studio_key_here
```
*(You can leave all other values in `.env` as their defaults — Docker Compose is already pre-configured for PostgreSQL and the MCP server.)*

### Step 3: Build & Start All Containers
Run:
```bash
docker compose up --build
```
*(The first build takes ~1–2 minutes to download Python, Node, and Postgres images. Subsequent starts take a few seconds.)*

On startup, the backend automatically:
- Creates all PostgreSQL tables
- Seeds the **static 24-product Apple Store catalog** (with official Apple product photos)
- Seeds demo customer accounts

### Step 4: Open the App in Your Browser
- **Apple Store & AI Specialist**: [http://localhost:3000](http://localhost:3000)
- **Backend Health Check**: [http://localhost:8000/api/health](http://localhost:8000/api/health)

You can click **Create Account** to register your own user in PostgreSQL, or sign in with the seeded demo account:
- **Email**: `alice@example.com`
- **Password**: `password123`

---

## Useful Commands

| Action | Command |
| :--- | :--- |
| Start in background | `docker compose up -d --build` |
| Stop all containers | `docker compose down` |
| Stop & wipe database (fresh start) | `docker compose down -v` |
| View live logs | `docker compose logs -f` |
| Run automated unit tests | `docker compose exec backend sh -c "PYTHONPATH=/app pytest -v /app/tests"` |

---

## Detailed Documentation & Diagrams

For a beginner-friendly deep dive into **how everything works** — including **High-Level Design (HLD)**, **Low-Level Design (LLD)**, **Sequence Diagrams**, **Storefront vs. Chat Flowcharts**, **MCP Integration**, **Context Management**, and **Guardrails** — read:

- **[Complete Architecture & Technical Guide (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md)**

Standalone Mermaid (`.mmd`) diagram files are also available in `docs/diagrams/`:
- [`docs/diagrams/hld.mmd`](docs/diagrams/hld.mmd) — High-Level Design (Docker services & connections)
- [`docs/diagrams/lld.mmd`](docs/diagrams/lld.mmd) — Low-Level Design (Routers, Agent, MCP Bridge, FastMCP)
- [`docs/diagrams/sequence_chat.mmd`](docs/diagrams/sequence_chat.mmd) — Chat Request & Streaming Thinking Sequence
- [`docs/diagrams/flow_store_vs_chat.mmd`](docs/diagrams/flow_store_vs_chat.mmd) — Direct Storefront UI vs. On-Demand AI Flow
