import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from .config import settings
from .db import engine
from .redis_client import close_redis, get_redis
from .routers import annotations, auth, books, content, progress

logging.basicConfig(level=settings.log_level)
log = logging.getLogger(__name__)

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings.books_dir.mkdir(parents=True, exist_ok=True)
    log.info("epub-reader started")
    yield
    await close_redis()
    await engine.dispose()


app = FastAPI(title="EPUB Reader", version="0.1.0", lifespan=lifespan)

app.include_router(auth.router, prefix="/api/auth", tags=["auth"])
app.include_router(books.router, prefix="/api/books", tags=["books"])
app.include_router(content.router, prefix="/api/books", tags=["content"])
app.include_router(progress.router, prefix="/api/books", tags=["progress"])
app.include_router(annotations.router, prefix="/api", tags=["annotations"])

app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception as e:
        return JSONResponse({"status": "degraded", "db": str(e)}, status_code=503)
    try:
        r = await get_redis()
        await r.ping()
    except Exception as e:
        return JSONResponse({"status": "degraded", "redis": str(e)}, status_code=503)
    return {"status": "ok"}


@app.get("/")
async def root():
    return FileResponse(STATIC_DIR / "index.html")
