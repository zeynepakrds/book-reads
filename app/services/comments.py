"""Kitap yorumları: okuma, üye yorumu ve yönetici işlemleri.

Web'in ``postComment`` kuralları: metin temizlenir (kontrol karakterleri atılır, satır sonları
sadeleşir), 2-500 karakter olmalıdır. Yazarın adı, rengi ve simgesi istekten DEĞİL oturumdaki
üyeden alınır ve üye profilini değiştirirse yorumlarında da güncel hâli görünür.

Yönetici, üyesiz ("editör") yorum ekleyebilir; bunlarda ad/renk/simge yorumun kendisinde durur.
"""

from __future__ import annotations

import re
import uuid
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth.rules import AVATAR_ICONS
from app.core.books.text import clean_text
from app.db.content import Comment
from app.db.models import Book
from app.db.users import User
from app.services.auth import aware, field_error
from app.services.books import CatalogError

MIN_LENGTH = 2
MAX_LENGTH = 500
AUTHOR_MAX = 40
_HEX = re.compile(r"^#[0-9a-f]{6}$")


def clean_body(raw: str) -> str:
    """Yorum metnini temizler ve uzunluğunu denetler."""
    body = clean_text(raw[: MAX_LENGTH * 4], multiline=True)
    if len(body) < MIN_LENGTH:
        raise field_error(422, "validation_error", "Yorumun biraz kısa kaldı.", {"text": "too_short"})
    if len(body) > MAX_LENGTH:
        raise field_error(
            422, "validation_error", f"Yorum en fazla {MAX_LENGTH} karakter olabilir.", {"text": "too_long"}
        )
    return body


def _book(session: Session, slug: str) -> Book:
    book = session.scalars(select(Book).where(Book.slug == slug)).first()
    if book is None:
        raise CatalogError(404, "book_not_found", "Kitap bulunamadı.")
    return book


def _iso(value: datetime) -> str:
    return aware(value).isoformat().replace("+00:00", "Z")


def to_out(comment: Comment, book_slug: str, user: User | None, *, viewer: User | None = None) -> dict:
    """Tarayıcıya giden yorum. Üyenin iç kimliği gönderilmez; yalnızca kendi yorumuysa ``mine``."""
    return {
        "id": str(comment.id),
        "book_slug": book_slug,
        "author": user.display_name if user else comment.author_name,
        "username": user.username if user else None,
        "color": user.avatar_color if user else comment.author_color,
        "icon": user.avatar_icon if user else comment.author_icon,
        "text": comment.body,
        "likes": comment.likes,
        "created_at": _iso(comment.created_at),
        "mine": bool(viewer and comment.user_id == viewer.id),
    }


def _query(session: Session, *conditions, limit: int | None = None, offset: int = 0):
    stmt = (
        select(Comment, Book.slug, User)
        .join(Book, Book.id == Comment.book_id)
        .outerjoin(User, User.id == Comment.user_id)
        .where(*conditions)
        .order_by(Comment.created_at.desc(), Comment.id)
    )
    if limit is not None:
        stmt = stmt.limit(limit).offset(offset)
    return session.execute(stmt).all()


def list_for_book(session: Session, book_slug: str, viewer: User | None = None) -> list[dict]:
    book = _book(session, book_slug)
    return [to_out(c, slug, u, viewer=viewer) for c, slug, u in _query(session, Comment.book_id == book.id)]


def create_member_comment(session: Session, user: User, book_slug: str, text: str) -> dict:
    body = clean_body(text)
    book = _book(session, book_slug)
    comment = Comment(
        id=uuid.uuid4(),
        book_id=book.id,
        user_id=user.id,
        author_name=user.display_name[:AUTHOR_MAX],
        author_color=user.avatar_color,
        author_icon=user.avatar_icon,
        body=body,
        likes=0,
    )
    session.add(comment)
    session.commit()
    session.refresh(comment)
    return to_out(comment, book.slug, user, viewer=user)


# --------------------------------------------------------------------------- yönetici


def admin_list(
    session: Session, book_slug: str | None, page: int, size: int
) -> dict:
    conditions = []
    if book_slug:
        conditions.append(Comment.book_id == _book(session, book_slug).id)
    total = session.scalar(select(func.count(Comment.id)).where(*conditions)) or 0
    rows = _query(session, *conditions, limit=size, offset=(page - 1) * size)
    return {
        "page": page,
        "size": size,
        "total": int(total),
        "items": [to_out(c, slug, u) for c, slug, u in rows],
    }


def _author_fields(name: str, color: str, icon: str | None) -> tuple[str, str, str | None]:
    problems: dict[str, str] = {}
    name = clean_text(name)
    if not 2 <= len(name) <= AUTHOR_MAX:
        problems["author"] = f"Yazar adı 2-{AUTHOR_MAX} karakter olmalı."
    color = color.strip().lower()
    if not _HEX.match(color):
        problems["color"] = "Renk #rrggbb biçiminde olmalı."
    if icon is not None and icon not in AVATAR_ICONS:
        problems["icon"] = "Geçersiz simge."
    if problems:
        raise field_error(422, "validation_error", "Yorum doğrulanamadı.", problems)
    return name, color, icon


def admin_create(
    session: Session, *, book_slug: str, author: str, color: str, icon: str | None, text: str
) -> dict:
    body = clean_body(text)
    name, color, icon = _author_fields(author, color, icon)
    book = _book(session, book_slug)
    comment = Comment(
        id=uuid.uuid4(), book_id=book.id, user_id=None, author_name=name,
        author_color=color, author_icon=icon, body=body, likes=0,
    )
    session.add(comment)
    session.commit()
    session.refresh(comment)
    return to_out(comment, book.slug, None)


def _get(session: Session, comment_id: uuid.UUID) -> Comment:
    comment = session.get(Comment, comment_id)
    if comment is None:
        raise CatalogError(404, "comment_not_found", "Yorum bulunamadı.")
    return comment


def admin_update(session: Session, comment_id: uuid.UUID, changes: dict) -> dict:
    """Metni ve (üyesiz yorumlarda) yazar bilgisini günceller."""
    comment = _get(session, comment_id)
    if changes.get("text") is not None:
        comment.body = clean_body(changes["text"])
    author_keys = {"author", "color", "icon"} & {k for k, v in changes.items() if v is not None}
    if author_keys:
        if comment.user_id is not None:
            raise CatalogError(409, "member_comment", "Üye yorumlarında yazar bilgisi değiştirilemez.")
        name, color, icon = _author_fields(
            changes.get("author") or comment.author_name,
            changes.get("color") or comment.author_color,
            changes.get("icon") if "icon" in author_keys else comment.author_icon,
        )
        comment.author_name, comment.author_color, comment.author_icon = name, color, icon
    session.commit()
    slug = session.scalar(select(Book.slug).where(Book.id == comment.book_id))
    user = session.get(User, comment.user_id) if comment.user_id else None
    return to_out(comment, slug, user)


def admin_delete(session: Session, comment_id: uuid.UUID) -> None:
    session.delete(_get(session, comment_id))
    session.commit()
