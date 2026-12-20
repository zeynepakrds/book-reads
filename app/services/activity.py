"""Arkadaşların oyun durumu ve son hareketleri (web'in arkadaşlar sayfası).

Web'in JSON deposundaki ``activity`` listesinin karşılığıdır, ama ayrı bir tabloda tutulmaz:
hareketler bitmiş quiz turlarından (``quiz_attempts``) ve verilen XP'den
(``user_completed_quizzes``) türetilir. Yalnızca kabul edilmiş arkadaşlar görünür; e-posta ya da
iç kimlik dönmez.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import Integer, Uuid, column, or_, select, table
from sqlalchemy.orm import Session

from app.db.content import QuizAttempt
from app.db.friends import Friendship
from app.db.models import Book
from app.db.users import User
from app.services.auth import aware
from app.services.gamification.read_service import GamificationReadService

FEED_SIZE = 15


def _friends(session: Session, me: uuid.UUID) -> list[tuple[uuid.UUID, User]]:
    rows = session.scalars(
        select(Friendship).where(
            Friendship.status == "accepted",
            or_(Friendship.user_low_id == me, Friendship.user_high_id == me),
        )
    ).all()
    out = []
    for row in rows:
        other_id = row.user_high_id if row.user_low_id == me else row.user_low_id
        other = session.get(User, other_id)
        if other is not None and other.is_active:
            out.append((row.id, other))
    return out


#: Oyunlaştırma tablosu ORM'de tanımlı değil (oyunlaştırma deposu ham SQL kullanır);
#: türleri doğru bağlansın diye (SQLite'ta UUID) hafif bir tablo tanımı kullanılır.
_COMPLETED_QUIZZES = table(
    "user_completed_quizzes",
    column("user_id", Uuid),
    column("quiz_id", Uuid),
    column("awarded_xp", Integer),
)


def _xp_by_attempt(session: Session, attempts: list[QuizAttempt]) -> dict[uuid.UUID, int]:
    """Her turun kazandırdığı XP.

    K2: quiz XP'si üye ve kitap başına bir kez verilir (``quiz_id`` = kitabın kimliği). XP'yi
    o üyenin o kitapta İLK bitirdiği tur kazanmıştır; sonraki turlar 0 XP'dir.
    """
    if not attempts:
        return {}
    users = {a.user_id for a in attempts}
    books = {a.book_id for a in attempts}
    t = _COMPLETED_QUIZZES
    awarded = {
        (uid, bid): int(xp)
        for uid, bid, xp in session.execute(
            select(t.c.user_id, t.c.quiz_id, t.c.awarded_xp).where(
                t.c.user_id.in_(users), t.c.quiz_id.in_(books)
            )
        ).all()
    }
    # Üye+kitap başına ilk biten tur (aynı anda bitenlerde kimliğe göre tek bir tur seçilir).
    first: dict[tuple[uuid.UUID, uuid.UUID], uuid.UUID] = {}
    for aid, uid, bid in session.execute(
        select(QuizAttempt.id, QuizAttempt.user_id, QuizAttempt.book_id)
        .where(
            QuizAttempt.user_id.in_(users),
            QuizAttempt.book_id.in_(books),
            QuizAttempt.finished_at.is_not(None),
        )
        .order_by(QuizAttempt.finished_at, QuizAttempt.id)
    ).all():
        first.setdefault((uid, bid), aid)
    return {
        a.id: awarded.get((a.user_id, a.book_id), 0) if first.get((a.user_id, a.book_id)) == a.id else 0
        for a in attempts
    }


def _activities(session: Session, user_ids: list[uuid.UUID], limit: int) -> list[dict[str, Any]]:
    if not user_ids:
        return []
    rows = session.execute(
        select(QuizAttempt, Book.slug, Book.title)
        .join(Book, Book.id == QuizAttempt.book_id)
        .where(QuizAttempt.user_id.in_(user_ids), QuizAttempt.finished_at.is_not(None))
        .order_by(QuizAttempt.finished_at.desc())
        .limit(limit)
    ).all()
    xp = _xp_by_attempt(session, [a for a, _, _ in rows])
    return [
        {
            "user_id": a.user_id,
            "book_slug": slug,
            "book_title": title,
            "correct_count": a.correct_count,
            "total": len(a.question_ids),
            "xp_gained": xp.get(a.id, 0),
            "at": aware(a.finished_at).isoformat().replace("+00:00", "Z"),
        }
        for a, slug, title in rows
    ]


def _public(user: User) -> dict[str, str]:
    return {
        "username": user.username,
        "display_name": user.display_name,
        "avatar_color": user.avatar_color,
        "avatar_icon": user.avatar_icon,
    }


def friends_activity(session: Session, reader: GamificationReadService, me: User) -> dict[str, Any]:
    """Her arkadaşın XP/seri/rozet sayısı ve son hareketi; ayrıca tüm arkadaşların son hareketleri."""
    friends = _friends(session, me.id)
    feed = _activities(session, [u.id for _, u in friends], FEED_SIZE)
    profiles = {u.id: u for _, u in friends}
    out_friends = []
    for friendship_id, user in friends:
        profile = reader.profile(str(user.id))
        last = next((a for a in feed if a["user_id"] == user.id), None)
        if last is None:
            found = _activities(session, [user.id], 1)
            last = found[0] if found else None
        out_friends.append({
            "friendship_id": str(friendship_id),
            **_public(user),
            "total_xp": profile["total_xp"],
            "weekly_xp": profile["weekly_xp"],
            "streak": profile["streak"]["current"],
            "level": profile["level"]["current"],
            "quizzes_completed": profile["stats"]["quizzes_completed"],
            "badge_count": sum(1 for b in profile["badges"] if b["earned"]),
            "last": None if last is None else {k: v for k, v in last.items() if k != "user_id"},
        })
    return {
        "friends": out_friends,
        "feed": [
            {**_public(profiles[a["user_id"]]), **{k: v for k, v in a.items() if k != "user_id"}}
            for a in feed
        ],
    }
