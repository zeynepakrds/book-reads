"""A5: oturumdaki üyenin tamamlanan kitap ve okuma istatistikleri.

Oyunlaştırma XP/seri kurallarını yeniden uygulamaz; mevcut profil servisini
ve aynı tamamlanma/okuma olayı tablolarını kullanır.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import Column, MetaData, Table, Uuid, func, select

from app.core.friends.rules import pair_of
from app.db.friends import Friendship
from app.services.books import CatalogError
from sqlalchemy.orm import Session

from app.api.deps import current_member, get_session
from app.api.gamification import read_service
from app.db.models import Book
from app.db.reading_logs import ReadingLog
from app.db.users import User, UserSession
from app.services.gamification.read_service import GamificationReadService

router = APIRouter(prefix="/api/v1/users/me", tags=["profile-stats"])

# Göç 0004 tarafından oluşturulan mevcut tablo; burada yeni tablo/göç oluşturulmaz.
completed_books = Table(
    "user_completed_books",
    MetaData(),
    Column("user_id", Uuid, nullable=False),
    Column("book_id", Uuid, nullable=False),
)

SessionDep = Annotated[Session, Depends(get_session)]
MemberDep = Annotated[tuple[User, UserSession], Depends(current_member)]
ReadServiceDep = Annotated[GamificationReadService, Depends(read_service)]


def reading_stats(session: Session, user: User, profile: dict[str, Any]) -> dict[str, Any]:
    """Tamamlanan kitap kategorileri ve son 12 haftanın sayfa toplamları."""
    categories = session.execute(
        select(
            func.coalesce(Book.category, "uncategorized").label("category"),
            func.count().label("books_completed"),
        )
        .select_from(completed_books.join(Book, completed_books.c.book_id == Book.id))
        .where(completed_books.c.user_id == user.id)
        .group_by(func.coalesce(Book.category, "uncategorized"))
        .order_by(func.count().desc(), func.coalesce(Book.category, "uncategorized").asc())
    ).all()

    current_week = date.fromisoformat(profile["week_start"])
    first_week = current_week - timedelta(weeks=11)
    next_week = current_week + timedelta(weeks=1)
    log_rows = session.execute(
        select(ReadingLog.effective_date, func.sum(ReadingLog.pages_read))
        .where(
            ReadingLog.user_id == user.id,
            ReadingLog.effective_date >= first_week,
            ReadingLog.effective_date < next_week,
        )
        .group_by(ReadingLog.effective_date)
    ).all()

    by_week: dict[date, int] = {}
    for effective_date, pages in log_rows:
        start = effective_date - timedelta(days=effective_date.weekday())
        by_week[start] = by_week.get(start, 0) + int(pages)

    return {
        "books_completed": profile["stats"]["books_completed"],
        "total_pages_read": profile["stats"]["total_pages_read"],
        "category_distribution": [
            {"category": category, "books_completed": int(count)}
            for category, count in categories
        ],
        "weekly_pages": [
            {
                "week_start": (first_week + timedelta(weeks=index)).isoformat(),
                "pages_read": by_week.get(first_week + timedelta(weeks=index), 0),
            }
            for index in range(12)
        ],
    }


@router.get("/stats", summary="Tamamlanan kitaplar, kategoriler ve son 12 haftalık okuma")
def my_stats(
    session: SessionDep,
    member: MemberDep,
    service: ReadServiceDep,
) -> dict[str, Any]:
    user = member[0]
    return reading_stats(session, user, service.profile(str(user.id)))


# Public-facing path uses a separate router to avoid /users/me prefix.
summary_router = APIRouter(prefix="/api/v1/users", tags=["profile-stats"])


@summary_router.get("/{username}/summary", summary="Kabul edilmiş arkadaşın sınırlı profil özeti")
def member_summary(
    username: str,
    session: SessionDep,
    member: MemberDep,
    service: ReadServiceDep,
) -> dict[str, Any]:
    viewer = member[0]
    target = session.scalar(select(User).where(User.username == username.strip().lower()))
    if target is None or not target.is_active:
        raise CatalogError(404, "profile_not_found", "Profil bulunamadı.")

    if target.id != viewer.id:
        low, high = pair_of(viewer.id, target.id)
        relation = session.scalar(
            select(Friendship).where(
                Friendship.user_low_id == low,
                Friendship.user_high_id == high,
                Friendship.status == "accepted",
            )
        )
        if relation is None:
            raise CatalogError(404, "profile_not_found", "Profil bulunamadı.")

    profile = service.profile(str(target.id))
    return {
        "username": target.username,
        "total_xp": profile["total_xp"],
        "level": profile["level"]["current"],
        "current_streak": profile["streak"]["current"],
        "books_completed": profile["stats"]["books_completed"],
        "badges": [
            {"code": badge["code"], "title": badge["title"]}
            for badge in profile["badges"]
            if badge["earned"]
        ],
    }
