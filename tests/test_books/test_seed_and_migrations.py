"""Tohum verisi (web ile uyum) ve Alembic göçü."""

from __future__ import annotations

import re
import uuid
from pathlib import Path

import pytest
from alembic import command
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.models import Book
from app.scripts import seed_books
from tests.test_books.conftest import ROOT, alembic_config

WEB_BOOKS = ROOT / "web" / "lib" / "data" / "books.ts"


def _web_field(name: str) -> list[str]:
    return re.findall(rf'^\s+{name}: "([^"]*)",$', WEB_BOOKS.read_text(encoding="utf-8"), re.M)


def _web_int(name: str) -> list[int]:
    return [int(v) for v in re.findall(rf"^\s+{name}: (-?\d+),$", WEB_BOOKS.read_text(encoding="utf-8"), re.M)]


# --------------------------------------------------------------------------- web ile uyum


@pytest.mark.skipif(not WEB_BOOKS.exists(), reason="web uygulaması yok")
def test_seed_json_matches_web_seed_books() -> None:
    """``web/lib/data/books.ts`` değişirse ``app/db/seed/books.json`` yeniden üretilmeli."""
    seed = seed_books.load_seed()
    assert [b["slug"] for b in seed] == _web_field("slug")
    assert [b["title"] for b in seed] == _web_field("title")
    assert [b["authors"][0] for b in seed] == _web_field("author")
    assert [b["category"] for b in seed] == _web_field("category")
    assert [b["cover_color"] for b in seed] == _web_field("color")
    assert [b["cover_ink"] for b in seed] == _web_field("ink")
    assert [b["cover_pattern"] for b in seed] == _web_field("pattern")
    assert [b["published_year"] for b in seed] == _web_int("year")
    assert [b["page_count"] for b in seed] == _web_int("pages")


def test_categories_and_patterns_match_web() -> None:
    from app.core.books.constants import CATEGORIES, COVER_PATTERNS

    types_ts = (ROOT / "web" / "lib" / "types.ts").read_text(encoding="utf-8")
    cat_block = types_ts.split("export type CategorySlug")[1].split(";")[0]
    pat_block = types_ts.split("export type CoverPattern")[1].split(";")[0]
    assert set(re.findall(r'"([^"]+)"', cat_block)) == set(CATEGORIES)
    assert set(re.findall(r'"([^"]+)"', pat_block)) == set(COVER_PATTERNS)


# --------------------------------------------------------------------------- tohumlama


def test_seed_is_idempotent_and_keeps_edits(session: Session) -> None:
    books = seed_books.load_seed()
    first = seed_books.seed(session, books)
    assert len(first["added"]) == 8 and first["skipped"] == []

    book = session.scalar(select(Book).where(Book.slug == "1984"))
    assert book is not None
    original_id = book.id
    book.tagline = "Yönetici düzenlemesi"
    session.commit()

    second = seed_books.seed(session, books)
    assert second["added"] == [] and len(second["skipped"]) == 8
    session.expire_all()
    book = session.scalar(select(Book).where(Book.slug == "1984"))
    assert book.id == original_id
    assert book.tagline == "Yönetici düzenlemesi"


def test_seed_dry_run_writes_nothing(session: Session) -> None:
    report = seed_books.seed(session, seed_books.load_seed(), dry_run=True)
    assert len(report["added"]) == 8
    assert session.scalar(select(Book.id)) is None


def test_seed_cli(db_url: str, engine: Engine, capsys: pytest.CaptureFixture) -> None:
    assert seed_books.main(["--database-url", db_url]) == 0
    assert "8 kitap eklendi" in capsys.readouterr().out
    assert seed_books.main(["--database-url", db_url, "--dry-run"]) == 0
    assert "0 kitap eklenecek" in capsys.readouterr().out


# --------------------------------------------------------------------------- göç ve kısıtlar


def test_migration_matches_model(engine: Engine) -> None:
    insp = inspect(engine)
    db_cols = {c["name"] for c in insp.get_columns("books")}
    model_cols = {c.name for c in Book.__table__.columns}
    assert db_cols == model_cols
    uniques = {tuple(u["column_names"]) for u in insp.get_unique_constraints("books")}
    assert {("slug",), ("isbn_13",), ("google_books_id",)} <= uniques


def test_migration_downgrade_and_upgrade(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'm.db').as_posix()}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.mark.parametrize(
    "over",
    [
        {"title": "   "},
        {"page_count": 0},
        {"published_year": 2200},
        {"source": "elle"},
        {"source": "google_books"},  # google_books_id olmadan
        {"category": "roman"},
        {"cover_pattern": "zigzag"},
        {"difficulty": 0},
        {"read_minutes": 0},
        {"cover_url": "http://x"},
    ],
)
def test_database_check_constraints(session: Session, over: dict) -> None:
    """Uygulama katmanı atlansa bile veritabanı geçersiz kaydı reddeder."""
    book = Book(
        id=uuid.uuid4(),
        slug=f"kitap-{uuid.uuid4().hex[:8]}",
        title="Başlık",
        authors=["Yazar"],
        source="manual",
        title_sort="x",
        search_text="x",
    )
    for k, v in over.items():
        setattr(book, k, v)
    session.add(book)
    with pytest.raises(IntegrityError):
        session.commit()
    session.rollback()


def test_postgres_only_constraints(session: Session, engine: Engine) -> None:
    if engine.dialect.name != "postgresql":
        pytest.skip("yalnızca PostgreSQL")
    for over in ({"slug": "Buyuk-Harf"}, {"authors": []}, {"isbn_13": "1234567890123"}, {"cover_ink": "red"}):
        book = Book(
            id=uuid.uuid4(), slug=f"k-{uuid.uuid4().hex[:8]}", title="B", authors=["Y"],
            source="manual", title_sort="x", search_text="x",
        )
        for k, v in over.items():
            setattr(book, k, v)
        session.add(book)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM books")).scalar() == 0
