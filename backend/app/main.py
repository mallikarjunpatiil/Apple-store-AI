import logging
import sys
from contextlib import asynccontextmanager
from pathlib import Path

_ROOT_DIR = Path(__file__).resolve().parent.parent.parent
if str(_ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(_ROOT_DIR))

from fastapi import FastAPI, HTTPException, Request  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse  # noqa: E402
from fastapi.staticfiles import StaticFiles  # noqa: E402
from sqlalchemy import text  # noqa: E402

from backend.app.config import settings  # noqa: E402
from backend.app.routers import auth, chat, products, users  # noqa: E402
from shared.db.seed import ensure_seeded  # noqa: E402
from shared.db.session import AsyncSessionLocal  # noqa: E402

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

_PUBLIC_DIR = _ROOT_DIR / "public"
_INDEX_FILE = _PUBLIC_DIR / "index.html"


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


if (_PUBLIC_DIR / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=str(_PUBLIC_DIR / "assets")), name="assets")


if _INDEX_FILE.is_file():
    @app.get("/", include_in_schema=False)
    async def serve_spa_root():
        return FileResponse(_INDEX_FILE)

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa_fallback(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        candidate = (_PUBLIC_DIR / full_path).resolve()
        if candidate.is_file() and _PUBLIC_DIR in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(_INDEX_FILE)
