"""0001_initial — schema completo (PROJECT_SCOPE §4.1).

Tabelas: users, books, user_books, reading_progress, annotations.
``reading_progress`` já inclui ``page_index`` e ``scroll_position``
(modo paginado / modo rolagem), que o modelo original não tinha.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False,
                  server_default="reader"),
        sa.Column("is_active", sa.Boolean(), nullable=False,
                  server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    op.create_table(
        "books",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("file_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("file_path", sa.String(512), nullable=False),
        sa.Column("title", sa.Text(), nullable=True),
        sa.Column("creator", sa.Text(), nullable=True),
        sa.Column("language", sa.String(32), nullable=True),
        sa.Column("identifier", sa.String(255), nullable=True),
        sa.Column("publisher", sa.Text(), nullable=True),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("opf_version", sa.String(8), nullable=True),
        sa.Column("rootfile_path", sa.String(512), nullable=True),
        sa.Column("spine_count", sa.Integer(), nullable=True),
        sa.Column("cover_href", sa.String(512), nullable=True),
        sa.Column("uploaded_by", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )
    op.create_index("ix_books_file_hash", "books", ["file_hash"], unique=True)

    op.create_table(
        "user_books",
        sa.Column("user_id", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("book_id", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("books.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("added_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )

    op.create_table(
        "reading_progress",
        sa.Column("user_id", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("book_id", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("books.id", ondelete="CASCADE"),
                  primary_key=True),
        sa.Column("spine_index", sa.Integer(), nullable=False,
                  server_default="0"),
        sa.Column("page_index", sa.Integer(), nullable=False,
                  server_default="0"),
        sa.Column("scroll_position", sa.Float(), nullable=False,
                  server_default="0.0"),
        sa.Column("updated_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), onupdate=sa.func.now()),
    )

    op.create_table(
        "annotations",
        sa.Column("id", postgresql.UUID(as_uuid=False), primary_key=True),
        sa.Column("user_id", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("book_id", postgresql.UUID(as_uuid=False),
                  sa.ForeignKey("books.id", ondelete="CASCADE"),
                  nullable=False),
        sa.Column("spine_index", sa.Integer(), nullable=False),
        sa.Column("cfi", sa.String(512), nullable=True),
        sa.Column("text_excerpt", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("color", sa.String(32), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now()),
    )


def downgrade() -> None:
    op.drop_table("annotations")
    op.drop_table("reading_progress")
    op.drop_table("user_books")
    op.drop_index("ix_books_file_hash", table_name="books")
    op.drop_table("books")
    op.drop_index("ix_users_email", table_name="users")
    op.drop_table("users")
