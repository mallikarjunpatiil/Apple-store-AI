import os
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from shared.db.models import Base

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


def _resolve_database_url_and_args() -> tuple[str, dict[str, Any]]:
    """Resolve DATABASE_URL with asyncpg normalization and SQLite fallback."""
    raw_url = os.getenv("DATABASE_URL", "").strip()
    if not raw_url:
        if (
            os.getenv("VERCEL")
            or os.getenv("AWS_LAMBDA_FUNCTION_NAME")
            or not os.access(".", os.W_OK)
        ):
            return "sqlite+aiosqlite:////tmp/shopping_bot.db", {
                "echo": False,
                "connect_args": {"check_same_thread": False},
            }
        return "sqlite+aiosqlite:///./shopping_bot.db", {
            "echo": False,
            "connect_args": {"check_same_thread": False},
        }

    if raw_url.startswith("postgres://"):
        raw_url = "postgresql+asyncpg://" + raw_url[len("postgres://") :]
    elif raw_url.startswith("postgresql://"):
        raw_url = "postgresql+asyncpg://" + raw_url[len("postgresql://") :]

    if raw_url.startswith("sqlite"):
        return raw_url, {
            "echo": False,
            "connect_args": {"check_same_thread": False},
        }

    # asyncpg does not accept libpq's sslmode query param; translate it to connect_args
    connect_args: dict[str, Any] = {}
    parsed = urlparse(raw_url)
    if parsed.query:
        params = parse_qs(parsed.query, keep_blank_values=True)
        sslmode_vals = params.pop("sslmode", None)
        if sslmode_vals:
            mode = sslmode_vals[0].lower()
            if mode in ("require", "verify-ca", "verify-full"):
                connect_args["ssl"] = "require"
        new_query = urlencode(params, doseq=True)
        raw_url = urlunparse(parsed._replace(query=new_query))

    kwargs: dict[str, Any] = {
        "echo": False,
        "pool_pre_ping": True,
        "pool_size": 10,
        "max_overflow": 20,
    }
    if connect_args:
        kwargs["connect_args"] = connect_args
    return raw_url, kwargs


DATABASE_URL, _ENGINE_KWARGS = _resolve_database_url_and_args()

engine: AsyncEngine = create_async_engine(DATABASE_URL, **_ENGINE_KWARGS)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def init_db() -> None:
    """Create all database tables if they do not exist and apply safe column migrations."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        if conn.dialect.name == "postgresql":
            await conn.execute(
                text("ALTER TABLE users ADD COLUMN IF NOT EXISTS password_hash VARCHAR(255)")
            )
            await conn.execute(
                text("ALTER TABLE chat_messages ADD COLUMN IF NOT EXISTS thinking_steps JSONB")
            )


@asynccontextmanager
async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """Provide a transactional scope around a series of operations."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
