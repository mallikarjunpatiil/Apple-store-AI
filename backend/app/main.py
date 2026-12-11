import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from backend.app.config import settings
from backend.app.routers import auth, chat, products, users
from shared.db.seed import ensure_seeded
from shared.db.session import AsyncSessionLocal

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logger.info("Initializing and seeding database...")
    await ensure_seeded()
    logger.info("Database ready.")
    yield


app = FastAPI(
    title="ShopMate AI - Shopping Bot API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def ensure_database_ready(request: Request, call_next):
    await ensure_seeded()
    return await call_next(request)


app.include_router(auth.router)
app.include_router(chat.router)
app.include_router(users.router)
app.include_router(products.router)


@app.get("/api/health")
async def health_check():
    async with AsyncSessionLocal() as session:
        await session.execute(text("SELECT 1"))
    return {"status": "healthy", "model": settings.LLM_MODEL}
