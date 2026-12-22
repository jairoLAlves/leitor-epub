"""0002_add_content_jsonb — coluna books.content (JSONB) + índice GIN.

O conteúdo estruturado do livro (metadata/toc/spine/blocos) vive em JSONB;
imagens e fontes continuam no Redis (asset CDN). Coluna nullable para não
quebrar livros já importados sem conteúdo — esses usam o fallback de
re-parse em ``routers/content.py``.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0002_add_content_jsonb"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("books", sa.Column("content", postgresql.JSONB(),
                                      nullable=True))
    op.create_index("ix_books_content_gin", "books", ["content"],
                    unique=False, postgresql_using="gin")


def downgrade() -> None:
    op.drop_index("ix_books_content_gin", table_name="books")
    op.drop_column("books", "content")
