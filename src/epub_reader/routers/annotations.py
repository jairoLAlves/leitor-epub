from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db import get_db
from ..deps import get_current_user
from ..models.annotation import Annotation
from ..models.book import UserBook
from ..models.user import User
from ..schemas.annotation import AnnotationCreate, AnnotationOut

router = APIRouter()


@router.get("/books/{book_id}/annotations", response_model=list[AnnotationOut])
async def list_anns(book_id: str,
                    user: User = Depends(get_current_user),
                    db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(
        select(Annotation)
        .where(Annotation.user_id == user.id, Annotation.book_id == book_id)
        .order_by(Annotation.created_at)
    )).scalars().all()
    return [AnnotationOut.model_validate(r) for r in rows]


@router.post("/books/{book_id}/annotations",
             response_model=AnnotationOut, status_code=201)
async def create_ann(book_id: str, body: AnnotationCreate,
                     user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    access = (await db.execute(
        select(UserBook).where(UserBook.user_id == user.id,
                               UserBook.book_id == book_id))).scalar_one_or_none()
    if not access:
        raise HTTPException(404, "book not found")
    ann = Annotation(user_id=user.id, book_id=book_id, **body.model_dump())
    db.add(ann)
    await db.commit()
    await db.refresh(ann)
    return AnnotationOut.model_validate(ann)


@router.delete("/annotations/{ann_id}", status_code=204)
async def delete_ann(ann_id: str,
                     user: User = Depends(get_current_user),
                     db: AsyncSession = Depends(get_db)):
    res = await db.execute(delete(Annotation).where(
        Annotation.id == ann_id, Annotation.user_id == user.id))
    if res.rowcount == 0:
        raise HTTPException(404, "annotation not found")
    await db.commit()
