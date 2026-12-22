from datetime import datetime
from uuid import uuid4
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from .base import Base


class Book(Base):
    __tablename__ = "books"
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True,
                                    default=lambda: str(uuid4()))
    file_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    creator: Mapped[str | None] = mapped_column(Text, nullable=True)
    language: Mapped[str | None] = mapped_column(String(32), nullable=True)
    identifier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    publisher: Mapped[str | None] = mapped_column(Text, nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    opf_version: Mapped[str | None] = mapped_column(String(8), nullable=True)
    rootfile_path: Mapped[str | None] = mapped_column(String(512), nullable=True)
    spine_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    cover_href: Mapped[str | None] = mapped_column(String(512), nullable=True)
    # Conteúdo estruturado do livro (blocos XSS-safe, sem HTML cru) — ver
    # services/jsonb_extractor.py. Texto fica aqui; imagens/fontes ficam no
    # Redis (asset CDN). Nullable: livros antigos podem não ter conteúdo.
    content: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    uploaded_by: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                 server_default=func.now())


class UserBook(Base):
    __tablename__ = "user_books"
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    book_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                server_default=func.now())


class ReadingProgress(Base):
    __tablename__ = "reading_progress"
    user_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    book_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False), ForeignKey("books.id", ondelete="CASCADE"), primary_key=True)
    spine_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Página dentro do capítulo (modo paginado por colunas) e posição de
    # rolagem 0.0–1.0 (modo rolagem). Adicionados na migration 0001.
    page_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    scroll_position: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now())
