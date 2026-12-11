"""books tablosu (docs/06 Bölüm 2)

Revision ID: 0001_create_books
Revises:
Create Date: 2026-12-11

Tablo ``app/db/models.py`` ile birebir aynıdır. PostgreSQL'de ayrıca düzenli
ifade ve dizi uzunluğu kısıtları eklenir (SQLite bunları desteklemez).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_create_books"
down_revision = None
branch_labels = None
depends_on = None

CATEGORIES = ("distopya", "dunya-klasikleri", "turk-edebiyati", "ilham")
PATTERNS = ("grid", "dots", "circle", "sun", "arc", "diag", "stripes", "wave")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    bind = op.get_bind()
    pg = bind.dialect.name == "postgresql"
    text_array = postgresql.ARRAY(sa.Text()) if pg else sa.JSON()
    json_doc = postgresql.JSONB() if pg else sa.JSON()
    now = sa.text("CURRENT_TIMESTAMP")

    op.create_table(
        "books",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("slug", sa.String(80), nullable=False),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("subtitle", sa.String(300)),
        sa.Column("authors", text_array, nullable=False),
        sa.Column("publisher", sa.String(200)),
        sa.Column("published_year", sa.SmallInteger()),
        sa.Column("language", sa.String(10)),
        sa.Column("description", sa.Text()),
        sa.Column("page_count", sa.Integer()),
        sa.Column("page_count_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("isbn_13", sa.String(13)),
        sa.Column("isbn_10", sa.String(10)),
        sa.Column("cover_url", sa.Text()),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("google_books_id", sa.String(32)),
        sa.Column("google_synced_at", sa.DateTime(timezone=True)),
        sa.Column("category", sa.String(40)),
        sa.Column("tagline", sa.String(160)),
        sa.Column(
            "summary",
            text_array,
            nullable=False,
            server_default=sa.text("'{}'") if pg else sa.text("'[]'"),
        ),
        sa.Column(
            "ideas",
            json_doc,
            nullable=False,
            server_default=sa.text("'[]'::jsonb") if pg else sa.text("'[]'"),
        ),
        sa.Column("read_minutes", sa.SmallInteger()),
        sa.Column("difficulty", sa.SmallInteger()),
        sa.Column("cover_color", sa.String(7)),
        sa.Column("cover_ink", sa.String(7)),
        sa.Column("cover_pattern", sa.String(10)),
        sa.Column("title_sort", sa.String(600), nullable=False),
        sa.Column("search_text", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.UniqueConstraint("slug", name="uq_books_slug"),
        sa.UniqueConstraint("isbn_13", name="uq_books_isbn_13"),
        sa.UniqueConstraint("google_books_id", name="uq_books_google_books_id"),
        sa.CheckConstraint("length(trim(title)) > 0", name="chk_books_title_not_blank"),
        sa.CheckConstraint("published_year BETWEEN -800 AND 2100", name="chk_books_year"),
        sa.CheckConstraint("page_count BETWEEN 1 AND 10000", name="chk_books_page_count"),
        sa.CheckConstraint(
            "cover_url IS NULL OR cover_url LIKE 'https://%'", name="chk_books_cover_https"
        ),
        sa.CheckConstraint(_in("source", ("manual", "google_books")), name="chk_books_source"),
        sa.CheckConstraint(
            "(source = 'google_books') = (google_books_id IS NOT NULL)",
            name="chk_books_google_source",
        ),
        sa.CheckConstraint(
            "category IS NULL OR " + _in("category", CATEGORIES), name="chk_books_category"
        ),
        sa.CheckConstraint("read_minutes BETWEEN 1 AND 60", name="chk_books_read_minutes"),
        sa.CheckConstraint("difficulty BETWEEN 1 AND 3", name="chk_books_difficulty"),
        sa.CheckConstraint(
            "cover_pattern IS NULL OR " + _in("cover_pattern", PATTERNS),
            name="chk_books_cover_pattern",
        ),
    )
    op.create_index("idx_books_category", "books", ["category"])
    op.create_index("idx_books_title_sort", "books", ["title_sort"])

    if pg:
        for name, expr in (
            ("chk_books_slug_format", "slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'"),
            ("chk_books_authors_nonempty", "cardinality(authors) >= 1"),
            ("chk_books_summary_max", "cardinality(summary) <= 6"),
            ("chk_books_ideas_array", "jsonb_typeof(ideas) = 'array' AND jsonb_array_length(ideas) <= 4"),
            ("chk_books_isbn_13", "isbn_13 ~ '^97[89][0-9]{10}$'"),
            ("chk_books_isbn_10", "isbn_10 ~ '^[0-9]{9}[0-9X]$'"),
            ("chk_books_cover_color", "cover_color ~ '^#[0-9a-fA-F]{6}$'"),
            ("chk_books_cover_ink", "cover_ink ~ '^#[0-9a-fA-F]{6}$'"),
        ):
            op.create_check_constraint(name, "books", expr)


def downgrade() -> None:
    op.drop_index("idx_books_title_sort", table_name="books")
    op.drop_index("idx_books_category", table_name="books")
    op.drop_table("books")
