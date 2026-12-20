"""Yönetim paneli uçları ve arkadaş akışı (``GET /api/v1/friends/activity``)."""

from __future__ import annotations

import uuid

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.content import Comment
from app.db.models import Book
from app.db.users import User, UserSession

ADMIN = "/api/v1/admin"


def play_round(client: TestClient, member, session: Session, slug: str = "1984") -> dict:
    from app.db.content import QuizQuestion

    started = client.post(
        "/api/v1/quiz/attempts", json={"book_slug": slug, "mode": "tek"}, headers=member.auth
    ).json()
    attempt = started["attempt_id"]
    for i, q in enumerate(started["questions"]):
        if i:
            client.post(f"/api/v1/quiz/attempts/{attempt}/next", headers=member.auth)
        right = session.get(QuizQuestion, uuid.UUID(q["id"])).correct_index
        res = client.post(
            f"/api/v1/quiz/attempts/{attempt}/answers",
            json={"question_id": q["id"], "choice": right if i else (right + 1) % 4},
            headers=member.auth,
        ).json()
    return res["summary"]


def befriend(client: TestClient, a, b) -> None:
    sent = client.post("/api/v1/friends/requests", json={"username": b.username}, headers=a.auth)
    assert sent.status_code == 201, sent.text
    incoming = client.get("/api/v1/friends", headers=b.auth).json()["incoming"][0]
    accepted = client.post(f"/api/v1/friends/requests/{incoming['friendship_id']}/accept", headers=b.auth)
    assert accepted.status_code == 200


# --------------------------------------------------------------------------- arkadaş akışı


def test_activity_shows_friends_only(client: TestClient, content: Session, ayse, member_factory, clock) -> None:
    mert, deniz = member_factory("mert"), member_factory("deniz")
    befriend(client, ayse, mert)
    summary = play_round(client, mert, content)
    play_round(client, deniz, content)  # arkadaş değil

    body = client.get("/api/v1/friends/activity", headers=ayse.auth).json()
    assert [f["username"] for f in body["friends"]] == ["mert"]
    friend = body["friends"][0]
    assert friend["total_xp"] == summary["xp_gained"] == 15
    assert friend["weekly_xp"] == 15
    assert friend["quizzes_completed"] == 1
    assert friend["last"]["book_slug"] == "1984" and friend["last"]["book_title"] == "1984"
    assert friend["last"]["correct_count"] == 3 and friend["last"]["xp_gained"] == 15
    assert [item["username"] for item in body["feed"]] == ["mert"]
    assert "email" not in friend and "user_id" not in body["feed"][0]


def test_activity_shows_xp_only_on_the_first_round_of_a_book(
    client: TestClient, content: Session, ayse, member_factory, clock
) -> None:
    """K2: aynı kitabın tekrar turları akışta 0 XP görünür; XP'yi ilk tur kazanmıştır."""
    mert = member_factory("mert")
    befriend(client, ayse, mert)
    assert play_round(client, mert, content)["xp_gained"] == 15
    clock.advance(60)
    assert play_round(client, mert, content)["xp_gained"] == 0
    feed = client.get("/api/v1/friends/activity", headers=ayse.auth).json()["feed"]
    assert [item["xp_gained"] for item in feed] == [0, 15]  # yeniden eskiye


def test_activity_requires_a_member(client: TestClient) -> None:
    assert client.get("/api/v1/friends/activity").status_code == 401


def test_activity_with_no_friends(client: TestClient, ayse) -> None:
    assert client.get("/api/v1/friends/activity", headers=ayse.auth).json() == {"friends": [], "feed": []}


# --------------------------------------------------------------------------- yönetim paneli


def test_admin_panel_needs_an_admin(client: TestClient, ayse) -> None:
    for path in ("/stats", "/users"):
        assert client.get(ADMIN + path).status_code == 401
        assert client.get(ADMIN + path, headers=ayse.auth).status_code == 403


def test_stats(client: TestClient, content: Session, admin_auth, ayse) -> None:
    stats = client.get(f"{ADMIN}/stats", headers=admin_auth).json()
    assert stats["books"] == 8 and stats["questions"] == 32 and stats["comments"] == 16
    assert stats["users"] == 2 and stats["users_today"] == 2
    assert stats["thin_books"] == []
    simyaci = next(b for b in stats["per_book"] if b["slug"] == "simyaci")
    assert simyaci["questions"] == 4 and simyaci["comments"] >= 1


def test_users_list_never_contains_password_hashes(client: TestClient, content: Session, admin_auth, ayse) -> None:
    client.post("/api/v1/comments", json={"book_slug": "1984", "text": "Merhaba"}, headers=ayse.auth)
    page = client.get(f"{ADMIN}/users", headers=admin_auth).json()
    assert page["total"] == 2
    row = next(u for u in page["items"] if u["username"] == "ayse")
    assert row["comments"] == 1 and row["open_sessions"] == 1
    assert "password_hash" not in row


def test_revoke_and_delete_member(client: TestClient, content: Session, session: Session, admin_auth, ayse) -> None:
    client.post("/api/v1/comments", json={"book_slug": "1984", "text": "Merhaba"}, headers=ayse.auth)
    res = client.delete(f"{ADMIN}/users/{ayse.user_id}/sessions", headers=admin_auth)
    assert res.json() == {"revoked": 1}
    assert client.get("/api/v1/auth/me", headers=ayse.auth).status_code == 401

    assert client.delete(f"{ADMIN}/users/{ayse.user_id}", headers=admin_auth).status_code == 204
    session.expire_all()
    assert session.get(User, uuid.UUID(ayse.user_id)) is None
    assert session.scalar(select(func.count(Comment.id)).where(Comment.user_id.is_not(None))) == 0
    assert client.delete(f"{ADMIN}/users/{ayse.user_id}", headers=admin_auth).status_code == 404


def test_admins_cannot_be_deleted_here(client: TestClient, session: Session, admin_auth) -> None:
    me = session.scalars(select(User).where(User.username == "editor.beyza")).one()
    res = client.delete(f"{ADMIN}/users/{me.id}", headers=admin_auth)
    assert res.status_code == 409


def test_admin_sessions(client: TestClient, session: Session, admin_auth) -> None:
    from tests.test_friends.conftest import PASSWORD

    client.post("/api/v1/admin/login", json={"identifier": "editor.beyza", "password": PASSWORD})
    listed = client.get(f"{ADMIN}/sessions", headers=admin_auth).json()["sessions"]
    assert len(listed) == 2 and sum(s["current"] for s in listed) == 1
    assert client.delete(f"{ADMIN}/sessions", headers=admin_auth).json() == {"revoked": 1}
    assert session.scalar(select(func.count()).select_from(UserSession).where(UserSession.kind == "admin")) == 1


def test_delete_book(client: TestClient, content: Session, admin_auth, ayse) -> None:
    books = {b.slug: b.id for b in content.scalars(select(Book))}
    assert client.delete(f"{ADMIN}/books/{books['donusum']}", headers=admin_auth).status_code == 204
    assert client.get("/api/v1/books/by-slug/donusum").status_code == 404

    log = client.post(
        "/api/v1/reading-logs",
        json={"book_id": str(books["1984"]), "pages_read": 10},
        headers={**ayse.auth, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert log.status_code == 200, log.text
    res = client.delete(f"{ADMIN}/books/{books['1984']}", headers=admin_auth)
    assert res.status_code == 409 and res.json()["error"]["code"] == "book_in_use"
    assert client.delete(f"{ADMIN}/books/{uuid.uuid4()}", headers=admin_auth).status_code == 404
