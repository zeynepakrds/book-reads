"""Yönetim paneli uçları (web'in ``/yonetim`` sayfaları için).

Hepsi yönetici yetkisi ister (yönetici oturumu ya da ``BOOKS_ADMIN_TOKEN``):

* ``GET /api/v1/admin/stats``: genel bakış sayıları, sorusu az olan kitaplar ve kitap başına
  soru/yorum sayıları.
* ``GET /api/v1/admin/users``: üye listesi (şifre özeti asla dönmez).
* ``DELETE /api/v1/admin/users/{id}/sessions``: üyenin tüm oturumlarını kapat.
* ``DELETE /api/v1/admin/users/{id}``: üyeyi sil (oturumları, oyun verisi, arkadaşlıkları,
  rafları, turları ve yorumları veritabanında ``ON DELETE CASCADE`` ile silinir).
* ``GET/DELETE /api/v1/admin/sessions``: yöneticinin kendi açık oturumları / diğerlerini kapat.
* ``DELETE /api/v1/admin/books/{id}``: kitabı sil. Okuma kaydı ya da rafta kaydı olan kitap
  silinmez (``409 book_in_use``): bu kayıtlar üyelerin XP geçmişidir.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import current_admin_session, get_session, require_admin
from app.api.schemas import ErrorResponse
from app.db.content import Comment, QuizQuestion
from app.db.models import Book
from app.db.users import User, UserSession
from app.services import auth as auth_svc
from app.services.books import CatalogError

SessionDep = Annotated[Session, Depends(get_session)]
AdminDep = Annotated[User | None, Depends(require_admin)]
AdminSessionDep = Annotated[tuple[User, UserSession], Depends(current_admin_session)]

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409)},
)

#: Bir kitapta önerilen en az soru sayısı (web'in genel bakış uyarısı).
MIN_QUESTIONS = 4


def _count(session: Session, column, *where) -> int:
    return int(session.scalar(select(func.count(column)).where(*where)) or 0)


@router.get("/stats", summary="Genel bakış sayıları")
def stats(_: AdminDep, session: SessionDep) -> dict[str, Any]:
    day_ago = auth_svc.utcnow() - timedelta(days=1)
    per_book = dict(
        session.execute(
            select(QuizQuestion.book_id, func.count(QuizQuestion.id)).group_by(QuizQuestion.book_id)
        ).tuples().all()
    )
    comments_per_book = dict(
        session.execute(
            select(Comment.book_id, func.count(Comment.id)).group_by(Comment.book_id)
        ).tuples().all()
    )
    books = session.execute(select(Book.id, Book.slug, Book.title).order_by(Book.title_sort)).all()
    return {
        "books": len(books),
        "questions": _count(session, QuizQuestion.id),
        "comments": _count(session, Comment.id),
        "comments_today": _count(session, Comment.id, Comment.created_at > day_ago),
        "users": _count(session, User.id),
        "users_today": _count(session, User.id, User.created_at > day_ago),
        "thin_books": [
            {"slug": slug, "title": title, "count": int(per_book.get(book_id, 0))}
            for book_id, slug, title in books
            if per_book.get(book_id, 0) < MIN_QUESTIONS
        ],
        "per_book": [
            {
                "id": str(book_id),
                "slug": slug,
                "questions": int(per_book.get(book_id, 0)),
                "comments": int(comments_per_book.get(book_id, 0)),
            }
            for book_id, slug, _title in books
        ],
    }


@router.get("/users", summary="Üyeler (en yeniler üstte)")
def list_users(
    _: AdminDep,
    session: SessionDep,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    now = auth_svc.utcnow()
    sessions = (
        select(func.count(UserSession.token_hash))
        .where(UserSession.user_id == User.id, UserSession.expires_at > now)
        .scalar_subquery()
    )
    comments = select(func.count(Comment.id)).where(Comment.user_id == User.id).scalar_subquery()
    rows = session.execute(
        select(User, sessions, comments).order_by(User.created_at.desc(), User.username).limit(size).offset((page - 1) * size)
    ).all()
    return {
        "page": page,
        "size": size,
        "total": _count(session, User.id),
        "items": [
            {
                "id": str(u.id),
                "username": u.username,
                "email": u.email,
                "display_name": u.display_name,
                "avatar_color": u.avatar_color,
                "avatar_icon": u.avatar_icon,
                "role": u.role,
                "is_active": u.is_active,
                "created_at": auth_svc.aware(u.created_at).isoformat(),
                "last_login_at": auth_svc.aware(u.last_login_at).isoformat() if u.last_login_at else None,
                "open_sessions": int(open_sessions or 0),
                "comments": int(comment_count or 0),
            }
            for u, open_sessions, comment_count in rows
        ],
    }


def _user(session: Session, user_id: uuid.UUID) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise CatalogError(404, "user_not_found", "Üye bulunamadı.")
    return user


@router.delete("/users/{user_id}/sessions", summary="Üyenin tüm oturumlarını kapat")
def revoke_user_sessions(user_id: uuid.UUID, _: AdminDep, session: SessionDep) -> dict[str, int]:
    user = _user(session, user_id)
    result = session.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.kind == "member")
    )
    session.commit()
    return {"revoked": int(result.rowcount or 0)}


@router.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Üyeyi sil")
def delete_user(user_id: uuid.UUID, admin: AdminDep, session: SessionDep) -> Response:
    user = _user(session, user_id)
    if admin is not None and admin.id == user.id:
        raise CatalogError(409, "cannot_delete_self", "Kendi hesabını buradan silemezsin.")
    if user.role == "admin":
        raise CatalogError(409, "cannot_delete_admin", "Yönetici hesabı silinemez; önce rolünü al.")
    # Bağlı satırları veritabanı siler (ON DELETE CASCADE); ORM ilişkilerine bırakılmaz.
    session.execute(delete(User).where(User.id == user.id))
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/sessions", summary="Açık yönetici oturumlarım")
def admin_sessions(admin: AdminSessionDep, session: SessionDep) -> dict[str, Any]:
    user, current = admin
    rows = [r for r in auth_svc.list_sessions(session, user) if r.kind == "admin"]
    return {
        "sessions": [
            {
                "id": r.token_hash[:12],
                "current": r.token_hash == current.token_hash,
                "created_at": auth_svc.aware(r.created_at).isoformat(),
                "last_seen_at": auth_svc.aware(r.last_seen_at).isoformat(),
                "expires_at": auth_svc.aware(r.expires_at).isoformat(),
                "user_agent": r.user_agent,
                "ip": str(r.ip) if r.ip else None,
            }
            for r in rows
        ]
    }


@router.delete("/sessions", summary="Bu oturum dışındaki yönetici oturumlarımı kapat")
def revoke_other_admin_sessions(admin: AdminSessionDep, session: SessionDep) -> dict[str, int]:
    user, current = admin
    result = session.execute(
        delete(UserSession).where(
            UserSession.user_id == user.id,
            UserSession.kind == "admin",
            UserSession.token_hash != current.token_hash,
        )
    )
    session.commit()
    return {"revoked": int(result.rowcount or 0)}


@router.delete("/books/{book_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Kitabı sil")
def delete_book(book_id: uuid.UUID, _: AdminDep, session: SessionDep) -> Response:
    book = session.get(Book, book_id)
    if book is None:
        raise CatalogError(404, "book_not_found", "Kitap bulunamadı.")
    try:
        session.execute(delete(Book).where(Book.id == book.id))
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise CatalogError(
            409, "book_in_use", "Bu kitabın okuma kayıtları ya da raf kayıtları var; silinemez."
        ) from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
