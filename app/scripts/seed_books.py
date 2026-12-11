"""Web'deki 8 başlangıç kitabını kataloğa aktarır (docs/06 Bölüm 7).

Kullanım::

    python -m app.scripts.seed_books            # DATABASE_URL'deki veritabanına
    python -m app.scripts.seed_books --dry-run  # yalnızca ne yapılacağını göster

Kurallar:
- Slug'lar DEĞİŞMEZ; her kitaba yeni bir UUID verilir.
- Kitap zaten varsa (aynı slug) dokunulmaz: içerik ezilmez, betik tekrar
  çalıştırılabilir.
- ``source = 'manual'``; sayfa sayısı ekip tarafından girildiği için doğrulanmış sayılır.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import BookCreate
from app.config import get_settings
from app.db.base import make_engine, make_session_factory
from app.db.models import Book
from app.services.books import create_book

SEED_FILE = Path(__file__).resolve().parent.parent / "db" / "seed" / "books.json"


def load_seed(path: Path = SEED_FILE) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return data["books"]


def seed(session: Session, books: list[dict[str, Any]], *, dry_run: bool = False) -> dict[str, list[str]]:
    """Eksik kitapları ekler. ``{"added": [...], "skipped": [...]}`` döner."""
    report: dict[str, list[str]] = {"added": [], "skipped": []}
    for raw in books:
        payload = BookCreate.model_validate(raw)  # aynı doğrulama kuralları
        slug = payload.slug or ""
        if session.scalar(select(Book.id).where(Book.slug == slug)) is not None:
            report["skipped"].append(slug)
            continue
        if not dry_run:
            create_book(session, payload.model_dump())
        report["added"].append(slug)
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Veritabanına yazma")
    parser.add_argument("--database-url", help="Varsayılan: DATABASE_URL ortam değişkeni")
    args = parser.parse_args(argv)

    url = args.database_url or get_settings().database_url
    engine = make_engine(url)
    factory = make_session_factory(engine)
    with factory() as session:
        report = seed(session, load_seed(), dry_run=args.dry_run)
    engine.dispose()

    verb = "eklenecek" if args.dry_run else "eklendi"
    print(f"{len(report['added'])} kitap {verb}: {', '.join(report['added']) or '-'}")
    print(f"{len(report['skipped'])} kitap zaten vardı: {', '.join(report['skipped']) or '-'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
