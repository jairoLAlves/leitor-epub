from datetime import datetime
from pydantic import BaseModel, ConfigDict


class AnnotationCreate(BaseModel):
    spine_index: int
    cfi: str | None = None
    text_excerpt: str | None = None
    note: str | None = None
    color: str | None = None


class AnnotationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    book_id: str
    spine_index: int
    cfi: str | None
    text_excerpt: str | None
    note: str | None
    color: str | None
    created_at: datetime
