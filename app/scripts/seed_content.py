"""Web'in quiz sorularını ve örnek yorumlarını backend'e aktarır.

Kaynak: ``app/db/seed/quiz_questions.json`` ve ``app/db/seed/comments.json`` (başlangıç içeriğinin
tek kaynağı). İlk sürümleri web'in eski ``lib/data`` dosyalarından üretilmişti; web artık veriyi
backend'den okuduğu için o dosyalar kaldırıldı.

Kullanım::

    python -m app.scripts.seed_books              # önce kitaplar (sorular kitaplara bağlı)
    python -m app.scripts.seed_content            # DATABASE_URL'deki veritabanına
    python -m app.scripts.seed_content --dry-run  # yalnızca ne yapılacağını göster

Kurallar:
- Web'deki kimlik (``1984-1``, ``c3``) ``seed_key`` sütununa yazılır; kayıt zaten varsa dokunulmaz.
  Betik tekrar çalıştırılabilir ve yöneticinin sonradan yaptığı düzenlemeleri ezmez.
- Kitabı katalogda olmayan kayıtlar atlanıp raporlanır.
- Yorumların tarihi web'deki gibi "şu kadar saat önce" (``hours_ago``) olarak hesaplanır.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.base import make_engine, make_session_factory
from app.db.content import Comment, QuizQuestion
from app.db.models import Book
from app.services.quiz import clean_question

SEED_DIR = Path(__file__).resolve().parent.parent / "db" / "seed"


def load_seed(directory: Path = SEED_DIR) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    questions = json.loads((directory / "quiz_questions.json").read_text(encoding="utf-8"))["questions"]
    comments = json.loads((directory / "comments.json").read_text(encoding="utf-8"))["comments"]
    return questions, comments


def _books(session: Session) -> dict[str, uuid.UUID]:
    return dict(session.execute(select(Book.slug, Book.id)).tuples().all())


def _existing(session: Session, column) -> set[str]:
    return {k for k in session.scalars(select(column).where(column.is_not(None)))}


def seed(
    session: Session,
    questions: list[dict[str, Any]],
    comments: list[dict[str, Any]],
    *,
    dry_run: bool = False,
    now: datetime | None = None,
) -> dict[str, list[str]]:
    """Eksik soru ve yorumları ekler; ``added_*``, ``skipped_*`` ve ``missing_book`` listelerini döner."""
    now = now or datetime.now(timezone.utc)
    books = _books(session)
    report: dict[str, list[str]] = {
        "added_questions": [], "skipped_questions": [],
        "added_comments": [], "skipped_comments": [], "missing_book": [],
    }
    have_q = _existing(session, QuizQuestion.seed_key)
    for raw in questions:
        key, book_id = raw["key"], books.get(raw["book_slug"])
        if key in have_q:
            report["skipped_questions"].append(key)
            continue
        if book_id is None:
            report["missing_book"].append(key)
            continue
        data = clean_question(raw["text"], raw["options"], raw["correct_index"], raw["explanation"])
        session.add(QuizQuestion(id=uuid.uuid4(), book_id=book_id, position=raw["position"], seed_key=key, **data))
        report["added_questions"].append(key)

    have_c = _existing(session, Comment.seed_key)
    for raw in comments:
        key, book_id = raw["key"], books.get(raw["book_slug"])
        if key in have_c:
            report["skipped_comments"].append(key)
            continue
        if book_id is None:
            report["missing_book"].append(key)
            continue
        created = now - timedelta(hours=raw["hours_ago"])
        session.add(Comment(
            id=uuid.uuid4(), book_id=book_id, user_id=None, author_name=raw["author"],
            author_color=raw["color"], author_icon=raw.get("icon"), body=raw["text"],
            likes=raw.get("likes", 0), seed_key=key, created_at=created, updated_at=created,
        ))
        report["added_comments"].append(key)

    if dry_run:
        session.rollback()
    else:
        session.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="Veritabanına yazma")
    parser.add_argument("--database-url", help="Varsayılan: DATABASE_URL ortam değişkeni")
    args = parser.parse_args(argv)

    engine = make_engine(args.database_url or get_settings().database_url)
    with make_session_factory(engine)() as session:
        report = seed(session, *load_seed(), dry_run=args.dry_run)
    engine.dispose()

    verb = "eklenecek" if args.dry_run else "eklendi"
    print(f"{len(report['added_questions'])} soru {verb}, {len(report['skipped_questions'])} soru zaten vardı.")
    print(f"{len(report['added_comments'])} yorum {verb}, {len(report['skipped_comments'])} yorum zaten vardı.")
    if report["missing_book"]:
        print(f"Kitabı katalogda olmadığı için atlandı: {', '.join(report['missing_book'])}")
        print("Önce kitapları yükleyin: python -m app.scripts.seed_books")
    return 0


if __name__ == "__main__":
    sys.exit(main())
