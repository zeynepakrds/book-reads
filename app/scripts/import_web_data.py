"""Web'in JSON deposunu (``web/data/ayrac-db.json``) bir kez backend'e taşır.

Web artık kendi deposunu kullanmıyor; bütün veri FastAPI'den geliyor. Bu betik eski dosyadaki
kayıtları, ``docs/10_users_auth_api.md`` Bölüm 5'teki kurallarla aktarır:

1. **Üyeler**: ``app.scripts.users.import_web_users`` (kullanıcı adı, e-posta, şifre özeti, ad,
   avatar, tarihler). Şifre özeti biçimi iki tarafta aynıdır (``scrypt:N:r:p:tuz:özet``), bu yüzden
   şifreler değişmez. Web kimliği ``users.legacy_id``'ye yazılır. Açık oturumlar taşınmaz.
2. **Kitaplar**: katalogda olmayan (yöneticinin web'de eklediği) kitaplar ``source = manual``
   olarak eklenir. Var olan kitaplara dokunulmaz.
3. **Sorular**: web kimliği ``seed_key``'e yazılır; aynı anahtar varsa atlanır.
4. **Yorumlar**: üyelerin yorumları ``legacy_id`` üzerinden yeni üyeye bağlanır; örnek yorumlar
   (üyesiz) olduğu gibi aktarılır. Aynı anahtar varsa atlanır.
5. **Arkadaşlıklar**: kabul edilmiş ve bekleyen istekler (iki üye de aktarıldıysa).

**Taşınmayanlar:** XP, seri, rozet ve quiz geçmişi. Web'in XP formülü (puan / 4) oyunlaştırma
motoruyla uyumsuzdu ve rozet kataloğu farklıydı; oyun verisi sıfırdan başlar (docs/10: "Oyun verisi
taşınmaz"). Yönetici oturumları ve denetim kayıtları da taşınmaz.

Kullanım (her zaman önce deneme)::

    python -m app.scripts.import_web_data web/data/ayrac-db.json --dry-run
    python -m app.scripts.import_web_data web/data/ayrac-db.json

Betik tekrar çalıştırılabilir: zaten aktarılmış kayıtlar atlanır.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import BookCreate
from app.config import get_settings
from app.db.base import make_engine, make_session_factory
from app.db.content import Comment, QuizQuestion
from app.db.friends import Friendship
from app.db.models import Book
from app.db.users import User
from app.scripts.users import import_web_users
from app.services.auth import field_error
from app.services.books import CatalogError, create_book
from app.services.comments import clean_body
from app.services.quiz import clean_question

SECTIONS = ("users", "books", "questions", "comments", "friendships")


def _when(value: Any) -> datetime | None:
    """Web'deki zaman damgası: milisaniye (sayı) ya da ISO metni."""
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc)
    if isinstance(value, str) and value:
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    return None


def _report() -> dict[str, list[str]]:
    return {"added": [], "skipped": [], "invalid": []}


def web_book_payload(raw: dict[str, Any]) -> dict[str, Any]:
    """Web'in ``Book`` biçimini backend'in ``BookCreate`` alanlarına çevirir."""
    return {
        "slug": raw.get("slug"),
        "title": raw.get("title"),
        "authors": [raw["author"]] if raw.get("author") else [],
        "published_year": raw.get("year"),
        "category": raw.get("category"),
        "page_count": raw.get("pages"),
        "read_minutes": raw.get("readMinutes"),
        "difficulty": raw.get("difficulty"),
        "cover_color": raw.get("color"),
        "cover_ink": raw.get("ink"),
        "cover_pattern": raw.get("pattern"),
        "tagline": raw.get("tagline"),
        "summary": raw.get("summary") or [],
        "ideas": raw.get("ideas") or [],
    }


def import_books(session: Session, books: list[dict[str, Any]], *, dry_run: bool) -> dict[str, list[str]]:
    report = _report()
    for raw in books:
        slug = str(raw.get("slug", ""))
        if session.scalar(select(Book.id).where(Book.slug == slug)) is not None:
            report["skipped"].append(slug)
            continue
        try:
            payload = BookCreate.model_validate(web_book_payload(raw))
        except ValidationError as exc:
            report["invalid"].append(f"{slug or '?'}: {exc.errors()[0]['msg']}")
            continue
        if not dry_run:
            create_book(session, payload.model_dump())
        report["added"].append(slug)
    return report


def _book_ids(session: Session) -> dict[str, uuid.UUID]:
    return dict(session.execute(select(Book.slug, Book.id)).tuples().all())


def _users_by_legacy(session: Session) -> dict[str, User]:
    return {u.legacy_id: u for u in session.scalars(select(User).where(User.legacy_id.is_not(None)))}


def import_questions(
    session: Session,
    questions: list[dict[str, Any]],
    *,
    dry_run: bool,
    planned_books: dict[str, uuid.UUID] | None = None,
) -> dict[str, list[str]]:
    report = _report()
    books = {**_book_ids(session), **(planned_books or {})}
    have = set(session.scalars(select(QuizQuestion.seed_key).where(QuizQuestion.seed_key.is_not(None))))
    position: dict[str, int] = {}
    for raw in questions:
        key, slug = str(raw.get("id", "")), str(raw.get("bookSlug", ""))
        position[slug] = position.get(slug, 0) + 1
        if key in have:
            report["skipped"].append(key)
            continue
        if slug not in books:
            report["invalid"].append(f"{key}: kitap katalogda yok ({slug})")
            continue
        try:
            data = clean_question(
                str(raw.get("text", "")), list(raw.get("options") or []),
                int(raw.get("correct", -1)), str(raw.get("explanation", "")),
            )
        except CatalogError as exc:
            report["invalid"].append(f"{key}: {exc.message}")
            continue
        if not dry_run:
            session.add(QuizQuestion(
                id=uuid.uuid4(), book_id=books[slug], position=position[slug], seed_key=key, **data
            ))
        report["added"].append(key)
    return report


def _comment_author(raw: dict[str, Any], users: dict[str, User]) -> User | None:
    legacy = raw.get("userId")
    if not legacy:
        return None
    user = users.get(str(legacy))
    if user is None:
        raise field_error(422, "user_not_imported", "Yorumun sahibi aktarılmamış.", {})
    return user


def import_comments(
    session: Session,
    comments: list[dict[str, Any]],
    *,
    dry_run: bool,
    planned_books: dict[str, uuid.UUID] | None = None,
    planned_users: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    report = _report()
    books = {**_book_ids(session), **(planned_books or {})}
    users = {**_users_by_legacy(session), **(planned_users or {})}
    have = set(session.scalars(select(Comment.seed_key).where(Comment.seed_key.is_not(None))))
    for raw in comments:
        key, slug = str(raw.get("id", "")), str(raw.get("bookSlug", ""))
        if key in have:
            report["skipped"].append(key)
            continue
        try:
            if slug not in books:
                raise field_error(422, "book_missing", f"kitap katalogda yok ({slug})", {})
            user = _comment_author(raw, users)
            body = clean_body(str(raw.get("text", "")))
        except CatalogError as exc:
            report["invalid"].append(f"{key}: {exc.message}")
            continue
        created = _when(raw.get("createdAt")) or datetime.now(timezone.utc)
        if not dry_run:
            session.add(Comment(
                id=uuid.uuid4(), book_id=books[slug], user_id=user.id if user else None,
                author_name=(user.display_name if user else str(raw.get("author") or "Okur"))[:40],
                author_color=user.avatar_color if user else str(raw.get("color") or "#5b4cf0")[:7],
                author_icon=user.avatar_icon if user else raw.get("icon"),
                body=body, likes=max(0, int(raw.get("likes") or 0)), seed_key=key[:40],
                created_at=created, updated_at=created,
            ))
        report["added"].append(key)
    return report


def import_friendships(
    session: Session,
    friendships: list[dict[str, Any]],
    *,
    dry_run: bool,
    planned_users: dict[str, Any] | None = None,
) -> dict[str, list[str]]:
    report = _report()
    users = {**_users_by_legacy(session), **(planned_users or {})}
    for raw in friendships:
        key = str(raw.get("id", "?"))
        a, b, requester = (users.get(str(raw.get(k))) for k in ("userLowId", "userHighId", "requesterId"))
        status = raw.get("status")
        if a is None or b is None or requester is None or status not in ("pending", "accepted"):
            report["invalid"].append(f"{key}: üyelerden biri aktarılmamış ya da durum geçersiz")
            continue
        low, high = sorted((a.id, b.id))
        exists = session.scalar(
            select(Friendship.id).where(Friendship.user_low_id == low, Friendship.user_high_id == high)
        )
        if exists is not None:
            report["skipped"].append(key)
            continue
        if not dry_run:
            session.add(Friendship(
                id=uuid.uuid4(), user_low_id=low, user_high_id=high, requester_id=requester.id,
                status=status, created_at=_when(raw.get("createdAt")) or datetime.now(timezone.utc),
                responded_at=_when(raw.get("respondedAt")) if status == "accepted" else None,
            ))
        report["added"].append(key)
    return report


def _planned(data: dict[str, Any], report: dict[str, dict]) -> tuple[dict[str, Any], dict[str, uuid.UUID]]:
    """Deneme modu için: bu çalıştırmada EKLENECEK üyelere ve kitaplara geçici kimlikler.

    Deneme modunda üyeler ve kitaplar yazılmaz; onlara bağlı soru, yorum ve arkadaşlıkların
    raporu gerçek çalıştırmayla aynı çıksın diye bunlar varmış gibi davranılır.
    """
    added_users = set(report["users"]["added"])
    users = {
        str(raw["id"]): SimpleNamespace(id=uuid.uuid4())
        for raw in data.get("users") or []
        if raw.get("id") and str(raw.get("username", "")).strip().lower() in added_users
    }
    books = {slug: uuid.uuid4() for slug in report["books"]["added"]}
    return users, books


def import_web_data(session: Session, data: dict[str, Any], *, dry_run: bool = False) -> dict[str, dict]:
    """Bütün bölümleri sırayla aktarır. Deneme modunda hiçbir şey yazılmaz; rapor, gerçek
    çalıştırmanın raporuyla aynıdır (eklenecek üye ve kitaplara bağlı kayıtlar da sayılır).
    """
    if data.get("version") != 3:
        raise ValueError("Beklenen web veri dosyası sürümü 3 (web/lib/server/db.ts).")
    report = {"users": import_web_users(session, list(data.get("users") or []), dry_run=dry_run)}
    report["books"] = import_books(session, list(data.get("books") or []), dry_run=dry_run)
    session.flush()
    users, books = _planned(data, report) if dry_run else ({}, {})
    report["questions"] = import_questions(
        session, list(data.get("questions") or []), dry_run=dry_run, planned_books=books
    )
    report["comments"] = import_comments(
        session, list(data.get("comments") or []), dry_run=dry_run, planned_books=books, planned_users=users
    )
    report["friendships"] = import_friendships(
        session, list(data.get("friendships") or []), dry_run=dry_run, planned_users=users
    )
    if dry_run:
        session.rollback()
    else:
        session.commit()
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="web/data/ayrac-db.json")
    parser.add_argument("--dry-run", action="store_true", help="Veritabanına yazma")
    parser.add_argument("--database-url", help="Varsayılan: DATABASE_URL ortam değişkeni")
    args = parser.parse_args(argv)

    data = json.loads(args.file.read_text(encoding="utf-8"))
    engine = make_engine(args.database_url or get_settings().database_url)
    with make_session_factory(engine)() as session:
        report = import_web_data(session, data, dry_run=args.dry_run)
    engine.dispose()

    verb = "aktarılacak" if args.dry_run else "aktarıldı"
    for name in SECTIONS:
        part = report[name]
        print(f"{name}: {len(part['added'])} {verb}, {len(part['skipped'])} zaten vardı, "
              f"{len(part['invalid'])} atlandı")
        for line in part["invalid"]:
            print(f"  - {line}")
    print("XP, seri ve rozetler taşınmaz; oyun verisi sıfırdan başlar.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
