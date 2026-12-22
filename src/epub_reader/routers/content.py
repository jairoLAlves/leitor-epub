from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from ..config import settings
from ..db import get_db
from ..deps import get_current_user
from ..models.book import Book, UserBook
from ..models.user import User
from ..redis_client import get_redis
from ..services.asset_cdn import AssetValidationError, get_asset
from ..services.epub_parser import extract_member, parse_epub
from ..services.jsonb_extractor import extract_book_jsonb
from ..services.magic import detect_mime
from ..services.ratelimit import check_rate_limit
from ..services.sanitizer import sanitize_chapter

router = APIRouter()


async def _authorized(book_id: str, user: User, db: AsyncSession) -> Book:
    book = (await db.execute(
        select(Book).join(UserBook, UserBook.book_id == Book.id)
        .where(Book.id == book_id, UserBook.user_id == user.id)
    )).scalar_one_or_none()
    if not book:
        raise HTTPException(404, "book not found")
    return book


def _content_or_fallback(book: Book) -> dict:
    """Devolve o JSONB gravado; se não houver, extrai na hora (fallback)."""
    if book.content:
        return book.content
    try:
        parsed = parse_epub(Path(book.file_path))
        return extract_book_jsonb(Path(book.file_path), parsed)
    except Exception as e:
        raise HTTPException(422, f"cannot extract book content: {e}") from e


@router.get("/{book_id}/chapters")
async def list_chapters(book_id: str,
                        user: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """Lista o spine com títulos (lido do JSONB; fallback: extração)."""
    book = await _authorized(book_id, user, db)
    content = _content_or_fallback(book)
    return {"chapters": [
        {"index": i, "id": s.get("id", ""), "href": s.get("href", ""),
         "title": s.get("title", "") or f"Capítulo {i + 1}"}
        for i, s in enumerate(content.get("spine", []))
    ]}


@router.get("/{book_id}/chapter/{spine_index}")
async def get_chapter(book_id: str, spine_index: int,
                      user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    """Capítulo como blocos JSONB (sem HTML cru).

    O frontend renderiza com DOM API. Livros sem JSONB caem no fallback de
    extração na hora; se isso também falhar, use o endpoint HTML sanitizado
    ``/content/{spine_index}``.
    """
    book = await _authorized(book_id, user, db)
    content = _content_or_fallback(book)
    spine = content.get("spine", [])
    if spine_index < 0 or spine_index >= len(spine):
        raise HTTPException(404, "spine index out of range")
    item = spine[spine_index]
    return {"index": spine_index, "href": item.get("href", ""),
            "title": item.get("title", "") or f"Capítulo {spine_index + 1}",
            "blocks": item.get("blocks", [])}


@router.get("/{book_id}/content/{spine_index}")
async def get_content(book_id: str, spine_index: int,
                      user: User = Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    book = await _authorized(book_id, user, db)
    parsed = parse_epub(Path(book.file_path))
    if spine_index < 0 or spine_index >= len(parsed.spine):
        raise HTTPException(404, "spine index out of range")
    item = parsed.spine[spine_index]
    raw = extract_member(Path(book.file_path), item.href, settings.max_asset_bytes)
    html = sanitize_chapter(raw, book_id=book_id, chapter_href=item.href)
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.get("/{book_id}/asset")
async def get_book_asset(book_id: str,
                         href: str = Query(..., min_length=1, max_length=1024),
                         user: User = Depends(get_current_user),
                         db: AsyncSession = Depends(get_db),
                         r: redis.Redis = Depends(get_redis)):
    # Rate limit: 60 assets/min por usuário (PROJECT_SCOPE §7.1).
    if not await check_rate_limit(r, f"asset:{user.id}", 60, 60):
        raise HTTPException(429, "rate limited")
    book = await _authorized(book_id, user, db)
    try:
        data = await get_asset(r, Path(book.file_path), book.file_hash, href,
                               settings.asset_ttl_seconds, settings.max_asset_bytes)
    except AssetValidationError as e:
        # Bytes não correspondem a imagem/fonte válida (magic bytes).
        raise HTTPException(415, f"asset inválido: {e}") from e
    except Exception as e:
        raise HTTPException(404, f"asset error: {e}") from e
    # Content-Type pelos magic bytes, nunca pela extensão declarada.
    ctype = detect_mime(data) or "application/octet-stream"
    return Response(
        content=data, media_type=ctype,
        headers={
            "Cache-Control": "private, max-age=604800",
            "X-Content-Type-Options": "nosniff",
        },
    )
