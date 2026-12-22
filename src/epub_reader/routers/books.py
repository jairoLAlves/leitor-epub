import json
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import redis.asyncio as redis

from ..config import settings
from ..db import get_db
from ..deps import get_current_user, require_admin
from ..models.book import Book, UserBook
from ..models.user import User
from ..redis_client import get_redis
from ..schemas.book import BookOut
from ..services.asset_cdn import AssetValidationError, get_asset
from ..services.epub_parser import EpubParseError, file_sha256, parse_epub
from ..services.jsonb_extractor import extract_book_jsonb
from ..services.magic import detect_mime

router = APIRouter()

# Cache Redis (PROJECT_SCOPE §4.2): OPF/TOC por hash do arquivo, TTL 1 dia.
_CACHE_TTL = 24 * 3600


def _book_out(book: Book) -> BookOut:
    out = BookOut.model_validate(book)
    out.has_content = book.content is not None
    return out


async def _cache_toc_spine(r: redis.Redis, book: Book, parsed) -> None:
    """Cacheia OPF/TOC no Redis (opf:<hash>, toc:<hash>, TTL 1 dia)."""
    try:
        await r.setex(f"opf:{book.file_hash}", _CACHE_TTL, json.dumps(
            {"title": parsed.title, "creator": parsed.creator,
             "language": parsed.language,
             "spine": [{"idref": s.idref, "href": s.href}
                       for s in parsed.spine]},
            ensure_ascii=False))
        await r.setex(f"toc:{book.file_hash}", _CACHE_TTL, json.dumps(
            _toc_dict(parsed.toc), ensure_ascii=False))
    except Exception:
        # Cache é best-effort: falhar aqui não pode derrubar o upload.
        pass


@router.post("", status_code=201, response_model=BookOut)
async def upload_book(file: UploadFile = File(...),
                      user: User = Depends(require_admin),
                      db: AsyncSession = Depends(get_db),
                      r: redis.Redis = Depends(get_redis)):
    if not file.filename or not file.filename.lower().endswith(".epub"):
        raise HTTPException(400, "only .epub allowed")
    settings.books_dir.mkdir(parents=True, exist_ok=True)
    # Nome temporário aleatório: o nome original do upload NUNCA vira
    # caminho no disco (um filename como "../../x.epub" escaparia do
    # books_dir). A extensão .epub é só cosmética aqui.
    tmp = settings.books_dir / f".upload-{uuid4().hex}.epub"
    total = 0
    try:
        with tmp.open("wb") as f:
            while chunk := await file.read(1 << 20):
                total += len(chunk)
                if total > settings.max_epub_bytes:
                    raise HTTPException(413, "epub too large")
                f.write(chunk)
        digest = file_sha256(tmp)
        final = settings.books_dir / f"{digest}.epub"
        shutil.move(str(tmp), final)
        try:
            parsed = parse_epub(final)
        except EpubParseError as e:
            final.unlink(missing_ok=True)
            raise HTTPException(422, f"cannot parse epub: {e}") from e
        existing = (await db.execute(
            select(Book).where(Book.file_hash == digest))).scalar_one_or_none()
        if existing:
            return _book_out(existing)
        # Extrai o conteúdo estruturado (JSONB). Se a extração recusar o
        # EPUB por segurança (zip bomb / zip-slip / grande demais), o upload
        # é rejeitado e o arquivo apagado — não se guarda um livro que não
        # pode ser lido. Outros erros (ex.: capítulo malformado) só zeram o
        # conteúdo: o livro fica legível pelo fallback de re-parse/HTML.
        try:
            content = extract_book_jsonb(final, parsed)
        except EpubParseError as e:
            final.unlink(missing_ok=True)
            raise HTTPException(422, f"cannot extract epub content: {e}") from e
        except Exception:
            content = None
        book = Book(
            file_hash=digest, file_path=str(final),
            title=parsed.title, creator=parsed.creator,
            language=parsed.language, identifier=parsed.identifier,
            publisher=parsed.publisher, description=parsed.description,
            opf_version=parsed.opf_version, rootfile_path=parsed.rootfile_path,
            spine_count=len(parsed.spine), cover_href=parsed.cover_href,
            content=content,
            uploaded_by=user.id,
        )
        db.add(book)
        await db.flush()
        db.add(UserBook(user_id=user.id, book_id=book.id))
        await db.commit()
        await db.refresh(book)
        await _cache_toc_spine(r, book, parsed)
        return _book_out(book)
    finally:
        tmp.unlink(missing_ok=True)


@router.get("", response_model=list[BookOut])
async def list_books(user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Book).join(UserBook, UserBook.book_id == Book.id)
        .where(UserBook.user_id == user.id)
    )).scalars().all()
    return [_book_out(r) for r in rows]


def _toc_dict(entries):
    return [{"label": e.label, "href": e.href, "children": _toc_dict(e.children)}
            for e in entries]


async def _get_owned_book(book_id: str, user: User,
                          db: AsyncSession) -> Book:
    book = (await db.execute(
        select(Book).join(UserBook, UserBook.book_id == Book.id)
        .where(Book.id == book_id, UserBook.user_id == user.id)
    )).scalar_one_or_none()
    if not book:
        raise HTTPException(404, "book not found")
    return book


@router.get("/{book_id}")
async def get_book(book_id: str,
                   user: User = Depends(get_current_user),
                   db: AsyncSession = Depends(get_db),
                   r: redis.Redis = Depends(get_redis)):
    book = await _get_owned_book(book_id, user, db)
    # Prefere o JSONB gravado; só re-parseia como fallback (livro antigo
    # sem content ou JSONB corrompido).
    if book.content:
        content = book.content
        toc = content.get("toc", [])
        spine = [{"index": i, "href": s.get("href", ""),
                  "title": s.get("title", "")}
                 for i, s in enumerate(content.get("spine", []))]
        return {"book": _book_out(book).model_dump(mode="json"),
                "toc": toc, "spine": spine}
    cached_toc = await r.get(f"toc:{book.file_hash}")
    if cached_toc:
        toc = json.loads(cached_toc)
        cached_opf = await r.get(f"opf:{book.file_hash}")
        spine = []
        if cached_opf:
            spine = [{"index": i, "href": s.get("href", "")}
                     for i, s in enumerate(
                         json.loads(cached_opf).get("spine", []))]
        return {"book": _book_out(book).model_dump(mode="json"),
                "toc": toc, "spine": spine}
    parsed = parse_epub(Path(book.file_path))
    await _cache_toc_spine(r, book, parsed)
    return {
        "book": _book_out(book).model_dump(mode="json"),
        "toc": _toc_dict(parsed.toc),
        "spine": [{"index": i, "href": s.href}
                  for i, s in enumerate(parsed.spine)],
    }


@router.get("/{book_id}/cover")
async def get_cover(book_id: str,
                    user: User = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db),
                    r: redis.Redis = Depends(get_redis)):
    """Serve a capa do livro via asset CDN (Redis, com auth)."""
    book = await _get_owned_book(book_id, user, db)
    if not book.cover_href:
        raise HTTPException(404, "book has no cover")
    try:
        data = await get_asset(r, Path(book.file_path), book.file_hash,
                               book.cover_href, settings.asset_ttl_seconds,
                               settings.max_asset_bytes)
    except AssetValidationError as e:
        raise HTTPException(415, f"cover inválida: {e}") from e
    except Exception as e:
        raise HTTPException(404, f"cover error: {e}") from e
    # Content-Type pelos magic bytes, nunca pela extensão declarada.
    ctype = detect_mime(data) or "image/jpeg"
    return Response(
        content=data, media_type=ctype,
        headers={"Cache-Control": "private, max-age=604800",
                 "X-Content-Type-Options": "nosniff"},
    )
