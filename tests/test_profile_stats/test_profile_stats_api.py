"""A5 kişisel istatistik ve arkadaş özeti API testleri (SQLite / PostgreSQL)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.db.models import Book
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
