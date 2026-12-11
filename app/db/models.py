"""``books`` tablosu (docs/06 Bölüm 2).

Tablo PostgreSQL için tasarlanmıştır (``TEXT[]``, ``JSONB``); testlerde SQLite'ta
da çalışsın diye bu türler SQLite'ta ``JSON`` olarak saklanır. Yalnızca
PostgreSQL'de çalışan kısıtlar (düzenli ifade, ``cardinality``) Alembic
göçünde eklenir: ``migrations/versions/0001_create_books.py``.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.books.constants import CATEGORIES, COVER_PATTERNS, SOURCES
from app.db.base import Base

TextArray = ARRAY(Text).with_variant(JSON(), "sqlite")
JsonDoc = JSONB().with_variant(JSON(), "sqlite")


def _in(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


class Book(Base):
    __tablename__ = "books"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(80), nullable=False)

    # Bibliyografik bilgiler
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String(300))
    authors: Mapped[list[str]] = mapped_column(TextArray, nullable=False)
    publisher: Mapped[str | None] = mapped_column(String(200))
    published_year: Mapped[int | None] = mapped_column(SmallInteger)
    language: Mapped[str | None] = mapped_column(String(10))
    description: Mapped[str | None] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    page_count_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    isbn_13: Mapped[str | None] = mapped_column(String(13))
    isbn_10: Mapped[str | None] = mapped_column(String(10))
    cover_url: Mapped[str | None] = mapped_column(Text)

    # Kaynak
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    google_books_id: Mapped[str | None] = mapped_column(String(32))
    google_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Uygulama içeriği (K4)
    category: Mapped[str | None] = mapped_column(String(40))
    tagline: Mapped[str | None] = mapped_column(String(160))
    summary: Mapped[list[str]] = mapped_column(TextArray, nullable=False, default=list)
    ideas: Mapped[list[dict]] = mapped_column(JsonDoc, nullable=False, default=list)
    read_minutes: Mapped[int | None] = mapped_column(SmallInteger)
    difficulty: Mapped[int | None] = mapped_column(SmallInteger)
    cover_color: Mapped[str | None] = mapped_column(String(7))
    cover_ink: Mapped[str | None] = mapped_column(String(7))
    cover_pattern: Mapped[str | None] = mapped_column(String(10))

    # Arama ve sıralama için türetilmiş alanlar (uygulama yazar; elle değiştirilmez)
    title_sort: Mapped[str] = mapped_column(String(600), nullable=False)
    search_text: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("slug", name="uq_books_slug"),
        UniqueConstraint("isbn_13", name="uq_books_isbn_13"),
        UniqueConstraint("google_books_id", name="uq_books_google_books_id"),
        CheckConstraint("length(trim(title)) > 0", name="chk_books_title_not_blank"),
        CheckConstraint("published_year BETWEEN -800 AND 2100", name="chk_books_year"),
        CheckConstraint("page_count BETWEEN 1 AND 10000", name="chk_books_page_count"),
        CheckConstraint(
            "cover_url IS NULL OR cover_url LIKE 'https://%'", name="chk_books_cover_https"
        ),
        CheckConstraint(_in("source", SOURCES), name="chk_books_source"),
        CheckConstraint(
            # Tek yönlü: Google'dan içe aktarılan kitabın Google kimliği olmalı; elle
            # eklenen kitap da sonradan Google'a bağlanabilir ve 'manual' kalır (0002).
            "source <> 'google_books' OR google_books_id IS NOT NULL",
            name="chk_books_google_source",
        ),
        CheckConstraint(
            "category IS NULL OR " + _in("category", CATEGORIES), name="chk_books_category"
        ),
        CheckConstraint("read_minutes BETWEEN 1 AND 60", name="chk_books_read_minutes"),
        CheckConstraint("difficulty BETWEEN 1 AND 3", name="chk_books_difficulty"),
        CheckConstraint(
            "cover_pattern IS NULL OR " + _in("cover_pattern", COVER_PATTERNS),
            name="chk_books_cover_pattern",
        ),
        Index("idx_books_category", "category"),
        Index("idx_books_title_sort", "title_sort"),
    )
