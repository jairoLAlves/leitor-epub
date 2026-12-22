from datetime import datetime
from pydantic import BaseModel, ConfigDict


class BookOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    file_hash: str
    title: str | None
    creator: str | None
    language: str | None
    publisher: str | None
    description: str | None
    opf_version: str | None
    spine_count: int | None
    cover_href: str | None
    created_at: datetime
    # True quando Book.content (JSONB) foi extraído. Os endpoints preenchem
    # este campo explicitamente a partir de `book.content is not None`.
    has_content: bool = False
