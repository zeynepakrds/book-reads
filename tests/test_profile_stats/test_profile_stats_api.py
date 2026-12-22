"""A5 kişisel istatistik ve arkadaş özeti API testleri (SQLite / PostgreSQL)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.api.gamification import build_read_service
from app.db.models import Book
from app.db.reading_logs import ReadingLog
from app.services.gamification.read_service import GamificationReadService
from tests.test_books.conftest import *  # noqa: F403  (ortak migration/DB fixture)
from tests.test_books.conftest import _pg_engine  # noqa: F401
from tests.test_friends.conftest import Member, member_factory  # noqa: F401


def test_profile_alias_matches_existing_endpoint(client: TestClient, member_factory) -> None:  # noqa: F811
    assert client.get("/api/v1/users/me/gamification").status_code == 401
    me = member_factory("profilci")
    old = client.get("/api/v1/gamification/me", headers=me.auth)
    new = client.get("/api/v1/users/me/gamification", headers=me.auth)
    assert old.status_code == new.status_code == 200
    assert old.json() == new.json()


def test_empty_stats_have_twelve_zero_weeks(client: TestClient, member_factory) -> None:  # noqa: F811
    assert client.get("/api/v1/users/me/stats").status_code == 401
    me = member_factory("bosokur")
    res = client.get("/api/v1/users/me/stats", headers=me.auth)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["books_completed"] == data["total_pages_read"] == 0
    assert data["category_distribution"] == []
    assert len(data["weekly_pages"]) == 12
    assert all(item["pages_read"] == 0 for item in data["weekly_pages"])
    assert data["weekly_pages"][-1]["week_start"] == client.get(
        "/api/v1/gamification/me", headers=me.auth
    ).json()["week_start"]


def test_reading_log_counts_once_even_after_idempotent_replay(
    client: TestClient, member_factory, seeded: Session  # noqa: F811
) -> None:
    me = member_factory("sayfaokur")
    book = seeded.scalar(select(Book).where(Book.page_count.is_not(None)))
    assert book is not None
    key = str(uuid.uuid4())
    headers = {**me.auth, "Idempotency-Key": key}
    body = {"book_id": str(book.id), "pages_read": 20}
    first = client.post("/api/v1/reading-logs", headers=headers, json=body)
    assert first.status_code == 200, first.text
    replay = client.post("/api/v1/reading-logs", headers=headers, json=body)
    assert replay.status_code == 200, replay.text
    res = client.get("/api/v1/users/me/stats", headers=me.auth)
    assert res.status_code == 200
    data = res.json()
    assert data["total_pages_read"] == 20
    assert sum(w["pages_read"] for w in data["weekly_pages"]) == 20


def test_summary_private_except_self_and_accepted_friends(
    client: TestClient, member_factory, engine: Engine  # noqa: F811
) -> None:
    me, friend = member_factory("kendiokur"), member_factory("arkadasokur")
    url = f"/api/v1/users/{friend.username}/summary"
    assert client.get(url).status_code == 401
    denied = client.get(url, headers=me.auth)
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "profile_not_found"

    myself = client.get(f"/api/v1/users/{me.username}/summary", headers=me.auth)
    assert myself.status_code == 200
    assert myself.json()["username"] == me.username

    uid1, uid2 = sorted((uuid.UUID(me.user_id), uuid.UUID(friend.user_id)))
    pg = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO friendships (id, user_low_id, user_high_id, requester_id, "
                "status, responded_at) VALUES (:id, :low, :high, :requester, "
                "'accepted', CURRENT_TIMESTAMP)"
            ),
            {
                "id": uuid.uuid4() if pg else uuid.uuid4().hex,
                "low": uid1 if pg else uid1.hex,
                "high": uid2 if pg else uid2.hex,
                "requester": uid1 if pg else uid1.hex,
            },
        )

    allowed = client.get(url, headers=me.auth)
    assert allowed.status_code == 200, allowed.text
    assert set(allowed.json()) == {
        "username", "total_xp", "level", "current_streak",
        "books_completed", "badges",
    }
    assert allowed.json()["badges"] == []

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE friendships SET status = 'blocked', blocked_by_id = :u "
                 "WHERE user_low_id = :low AND user_high_id = :high"),
            {
                "u": uid1 if pg else uid1.hex,
                "low": uid1 if pg else uid1.hex,
                "high": uid2 if pg else uid2.hex,
            },
        )
    assert client.get(url, headers=me.auth).status_code == 404

    with engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET is_active = :inactive WHERE id = :u"),
            {"inactive": False, "u": uuid.UUID(friend.user_id) if pg else uuid.UUID(friend.user_id).hex},
        )
    assert client.get(url, headers=me.auth).status_code == 404



def test_pending_friendship_is_private_until_accepted_in_both_directions(
    client: TestClient, member_factory  # noqa: F811
) -> None:
    sender = member_factory("istekgonderen")
    receiver = member_factory("istekalan")
    sender_url = f"/api/v1/users/{sender.username}/summary"
    receiver_url = f"/api/v1/users/{receiver.username}/summary"

    unknown = client.get("/api/v1/users/bulunmayanokur/summary", headers=sender.auth)
    assert unknown.status_code == 404
    assert unknown.json()["error"]["code"] == "profile_not_found"

    requested = client.post(
        "/api/v1/friends/requests",
        headers=sender.auth,
        json={"username": receiver.username},
    )
    assert requested.status_code == 201, requested.text

    for viewer, url in ((sender, receiver_url), (receiver, sender_url)):
        response = client.get(url, headers=viewer.auth)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "profile_not_found"

    accepted = client.post(
        "/api/v1/friends/requests",
        headers=receiver.auth,
        json={"username": sender.username},
    )
    assert accepted.status_code in (200, 201), accepted.text

    for viewer, url, expected_username in (
        (sender, receiver_url, receiver.username),
        (receiver, sender_url, sender.username),
    ):
        response = client.get(url, headers=viewer.auth)
        assert response.status_code == 200, response.text
        assert response.json()["username"] == expected_username


def _clock(client: TestClient, engine: Engine, now: datetime) -> None:
    """All endpoint dates use the same fixed test instant."""
    reader = build_read_service(engine)._reader
    client.app.state.gamification_read_service = GamificationReadService(
        reader, clock=lambda: now
    )


def test_completed_book_categories_include_null_and_count_uniquely(
    client: TestClient, engine: Engine, seeded: Session, member_factory  # noqa: F811
) -> None:
    me = member_factory("kategoriokur")
    books = seeded.scalars(select(Book).order_by(Book.slug).limit(3)).all()
    assert len(books) == 3
    for book, category in zip(books, ("distopya", "distopya", None), strict=True):
        book.category = category
    seeded.commit()

    pg = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        for book in books:
            conn.execute(
                text("INSERT INTO user_completed_books "
                     "(user_id, book_id, book_pages, awarded_xp) "
                     "VALUES (:u, :b, 100, 0)"),
                {
                    "u": uuid.UUID(me.user_id) if pg else uuid.UUID(me.user_id).hex,
                    "b": book.id if pg else book.id.hex,
                },
            )

    result = client.get("/api/v1/users/me/stats", headers=me.auth)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["books_completed"] == 3
    assert body["category_distribution"] == [
        {"category": "distopya", "books_completed": 2},
        {"category": "uncategorized", "books_completed": 1},
    ]
    assert body["books_completed"] == client.get(
        "/api/v1/gamification/me", headers=me.auth
    ).json()["stats"]["books_completed"]


def test_weekly_pages_cross_year_and_exclude_older_events(
    client: TestClient, engine: Engine, seeded: Session, member_factory  # noqa: F811
) -> None:
    me = member_factory("yilsonuokur")
    _clock(client, engine, datetime(2027, 1, 2, 10, tzinfo=timezone.utc))
    book = seeded.scalar(select(Book))
    assert book is not None
    for day, pages in [
        (date(2026, 12, 28), 11),
        (date(2026, 12, 31), 13),
        (date(2027, 1, 1), 17),
        (date(2026, 12, 21), 7),
        (date(2026, 10, 5), 99),  # previous to the 12-week window
    ]:
        seeded.add(ReadingLog(
            id=uuid.uuid4(),
            user_id=uuid.UUID(me.user_id),
            book_id=book.id,
            idempotency_key=uuid.uuid4(),
            effective_date=day,
            pages_read=pages,
            response_snapshot={},
        ))
    seeded.commit()

    response = client.get("/api/v1/users/me/stats", headers=me.auth)
    assert response.status_code == 200, response.text
    weeks = response.json()["weekly_pages"]
    assert len(weeks) == 12
    assert [w["week_start"] for w in weeks] == [
        (date(2026, 10, 12) + timedelta(weeks=i)).isoformat()
        for i in range(12)
    ]
    assert weeks[-1] == {"week_start": "2026-12-28", "pages_read": 41}
    assert weeks[-2] == {"week_start": "2026-12-21", "pages_read": 7}
    assert sum(item["pages_read"] for item in weeks) == 48
    assert response.json()["total_pages_read"] == 147


def test_summary_uses_settled_streak_computed_level_and_earned_badges(
    client: TestClient, engine: Engine, member_factory  # noqa: F811
) -> None:
    me = member_factory("rozetokur")
    _clock(client, engine, datetime(2026, 12, 16, 9, tzinfo=timezone.utc))
    pg = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO user_gamification "
                 "(user_id, total_xp, current_level, current_streak, "
                 "longest_streak, freeze_credits, streak_settled_through) "
                 "VALUES (:u, 1650, 1, 5, 5, 0, :day)"),
            {
                "u": uuid.UUID(me.user_id) if pg else uuid.UUID(me.user_id).hex,
                "day": date(2026, 12, 13) if pg else "2026-12-13",
            },
        )

    result = client.get(f"/api/v1/users/{me.username}/summary", headers=me.auth)
    assert result.status_code == 200, result.text
    body = result.json()
    assert body["level"] == 5  # recalculated from XP, not the stale stored level 1
    assert body["current_streak"] == 0  # missed days settle the stale streak 5
    assert body["total_xp"] == 1650
    assert body["badges"]
    assert {badge["code"] for badge in body["badges"]} == {"rising_star"}
    assert all(set(badge) == {"code", "title"} for badge in body["badges"])
