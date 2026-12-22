"""Schemas do progresso de leitura (routers/progress.py)."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProgressUpdate(BaseModel):
    spine_index: int = Field(ge=0)
    page_index: int = Field(default=0, ge=0)
    scroll_position: float = Field(default=0.0, ge=0.0, le=1.0)


class ProgressOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    book_id: str
    spine_index: int
    page_index: int = 0
    scroll_position: float = 0.0
    updated_at: datetime | None = None
