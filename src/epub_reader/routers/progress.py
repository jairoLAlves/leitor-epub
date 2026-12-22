"""Progresso de leitura — previsto no PROJECT_SCOPE §6, faltava em ebook/.

GET  /api/books/{id}/progress  -> progresso atual (ou zeros, sem criar linha)
PUT  /api/books/{id}/progress  {spine_index, page_index?, scroll_position?}
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..deps import get_current_user
from ..models.book import Book, ReadingProgress, UserBook
from ..models.user import User
from ..schemas.progress import ProgressOut, ProgressUpdate

router = APIRouter()


async def _check_access(book_id: str, user: User,
                        db: AsyncSession) -> None:
    access = (await db.execute(
        select(UserBook).where(UserBook.user_id == user.id,
                               UserBook.book_id == book_id)
    )).scalar_one_or_none()
    if not access:
        raise HTTPException(404, "book not found")


@router.get("/{book_id}/progress", response_model=ProgressOut)
async def get_progress(book_id: str,
                       user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    await _check_access(book_id, user, db)
    row = (await db.execute(
        select(ReadingProgress).where(
            ReadingProgress.user_id == user.id,
            ReadingProgress.book_id == book_id)
    )).scalar_one_or_none()
    if row is None:
        return ProgressOut(book_id=book_id, spine_index=0, page_index=0,
                           scroll_position=0.0, updated_at=None)
    return ProgressOut.model_validate(row)


@router.put("/{book_id}/progress", response_model=ProgressOut)
async def put_progress(book_id: str, body: ProgressUpdate,
                       user: User = Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    await _check_access(book_id, user, db)
    book = (await db.execute(
        select(Book).where(Book.id == book_id))).scalar_one_or_none()
    if book is None:
        raise HTTPException(404, "book not found")
    spine_count = book.spine_count or 0
    if spine_count and body.spine_index >= spine_count:
        raise HTTPException(400, "spine_index out of range")
    row = (await db.execute(
        select(ReadingProgress).where(
            ReadingProgress.user_id == user.id,
            ReadingProgress.book_id == book_id)
    )).scalar_one_or_none()
    if row is None:
        row = ReadingProgress(user_id=user.id, book_id=book_id,
                              spine_index=body.spine_index,
                              page_index=body.page_index,
                              scroll_position=body.scroll_position)
        db.add(row)
    else:
        row.spine_index = body.spine_index
        row.page_index = body.page_index
        row.scroll_position = body.scroll_position
    await db.commit()
    await db.refresh(row)
    return ProgressOut.model_validate(row)
