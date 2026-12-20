"""Yorum uçları, soru/yorum yönetici uçları ve içerik tohum betiği."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.rate_limit import SlidingWindowLimiter
from app.db.content import Comment, QuizQuestion
from tests.test_books.conftest import ADMIN_TOKEN

COMMENTS = "/api/v1/comments"
ADMIN_Q = "/api/v1/admin/questions"
ADMIN_C = "/api/v1/admin/comments"

QUESTION = {
    "book_slug": "1984",
    "text": "Romanın geçtiği ülkenin adı nedir?",
    "options": ["Okyanusya", "Avrasya", "Doğu Asya", "Ingsoc"],
    "correct_index": 0,
    "explanation": "Londra, Okyanusya'nın Havaşeridi Bir eyaletindedir.",
}


# --------------------------------------------------------------------------- yorumlar


def test_book_comments_are_newest_first(client: TestClient, content: Session) -> None:
    items = client.get(COMMENTS, params={"book": "1984"}).json()["items"]
    assert [i["author"] for i in items] == ["Elif Kaya", "Mert Aydın"]  # 50 sa önce, 120 sa önce
    assert items[0]["likes"] == 12
    assert items[0]["mine"] is False and items[0]["username"] is None
    assert client.get(COMMENTS, params={"book": "yok"}).status_code == 404


def test_member_comment_uses_the_session_profile(client: TestClient, content: Session, ayse) -> None:
    res = client.post(
        COMMENTS,
        json={"book_slug": "1984", "text": "  Harika\u200b bir kitap!\r\n\r\n\r\n\r\nTekrar okuyacağım.  ", "author": "Sahte"},
        headers=ayse.auth,
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["text"] == "Harika bir kitap!\n\nTekrar okuyacağım."
    assert body["username"] == "ayse" and body["mine"] is True
    assert "user_id" not in body

    client.patch("/api/v1/users/me", json={"display_name": "Ayşe Okur"}, headers=ayse.auth)
    items = client.get(COMMENTS, params={"book": "1984"}, headers=ayse.auth).json()["items"]
    assert items[0]["author"] == "Ayşe Okur" and items[0]["mine"] is True
    assert client.get(COMMENTS, params={"book": "1984"}).json()["items"][0]["mine"] is False


@pytest.mark.parametrize("text,status", [("a", 422), ("x" * 501, 422), ("İyi", 201)])
def test_comment_length(client: TestClient, content: Session, ayse, text: str, status: int) -> None:
    res = client.post(COMMENTS, json={"book_slug": "1984", "text": text}, headers=ayse.auth)
    assert res.status_code == status


def test_commenting_requires_a_member(client: TestClient, content: Session, admin_auth) -> None:
    assert client.post(COMMENTS, json={"book_slug": "1984", "text": "Merhaba"}).status_code == 401
    # yönetici oturumu üye yetkisi vermez
    res = client.post(COMMENTS, json={"book_slug": "1984", "text": "Merhaba"}, headers=admin_auth)
    assert res.status_code == 401


def test_comment_rate_limit(client: TestClient, content: Session, ayse) -> None:
    client.app.state.comment_user_limiter = SlidingWindowLimiter(1, 600)
    ok = client.post(COMMENTS, json={"book_slug": "1984", "text": "Birinci"}, headers=ayse.auth)
    assert ok.status_code == 201
    res = client.post(COMMENTS, json={"book_slug": "1984", "text": "İkinci"}, headers=ayse.auth)
    assert res.status_code == 429


# --------------------------------------------------------------------------- yönetici: sorular


def test_admin_question_endpoints_need_an_admin(client: TestClient, content: Session, ayse) -> None:
    assert client.get(ADMIN_Q).status_code == 401
    assert client.get(ADMIN_Q, headers=ayse.auth).status_code == 403
    assert client.post(ADMIN_Q, json=QUESTION, headers=ayse.auth).status_code == 403


def test_admin_can_create_edit_and_delete_a_question(client: TestClient, content: Session, admin_auth) -> None:
    created = client.post(ADMIN_Q, json=QUESTION, headers=admin_auth)
    assert created.status_code == 201, created.text
    q = created.json()
    assert q["correct_index"] == 0 and q["position"] == 5

    listed = client.get(ADMIN_Q, params={"book": "1984"}, headers=admin_auth).json()["items"]
    assert len(listed) == 5 and "correct_index" in listed[0]
    public = client.get("/api/v1/quiz/questions", params={"book": "1984"}).json()["items"]
    assert public[-1]["id"] == q["id"] and "correct_index" not in public[-1]

    patched = client.patch(f"{ADMIN_Q}/{q['id']}", json={"correct_index": 3, "book_slug": "simyaci"}, headers=admin_auth)
    assert patched.status_code == 200, patched.text
    assert patched.json()["correct_index"] == 3 and patched.json()["book_slug"] == "simyaci"

    assert client.delete(f"{ADMIN_Q}/{q['id']}", headers=admin_auth).status_code == 204
    assert client.delete(f"{ADMIN_Q}/{q['id']}", headers=admin_auth).status_code == 404


def test_service_token_can_manage_questions(client: TestClient, content: Session) -> None:
    res = client.post(ADMIN_Q, json=QUESTION, headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    assert res.status_code == 201


@pytest.mark.parametrize(
    "change,field",
    [
        ({"options": ["Aynı", "aynı", "C", "D"]}, "options"),
        ({"text": "Kısa"}, "text"),
        ({"explanation": "yok"}, "explanation"),
        ({"options": ["A", "B", "C", ""]}, "options.3"),
    ],
)
def test_question_validation(client: TestClient, content: Session, admin_auth, change: dict, field: str) -> None:
    res = client.post(ADMIN_Q, json={**QUESTION, **change}, headers=admin_auth)
    assert res.status_code == 422
    assert field in [d["loc"][-1] for d in res.json()["error"]["details"]]


def test_question_for_unknown_book(client: TestClient, content: Session, admin_auth) -> None:
    res = client.post(ADMIN_Q, json={**QUESTION, "book_slug": "yok"}, headers=admin_auth)
    assert res.status_code == 404


# --------------------------------------------------------------------------- yönetici: yorumlar


def test_admin_comment_endpoints(client: TestClient, content: Session, admin_auth, ayse) -> None:
    assert client.get(ADMIN_C, headers=ayse.auth).status_code == 403
    page = client.get(ADMIN_C, params={"size": 5}, headers=admin_auth).json()
    assert page["total"] == 16 and len(page["items"]) == 5

    created = client.post(
        ADMIN_C,
        json={"book_slug": "1984", "author": "Editör", "color": "#5B4CF0", "icon": "kedi", "text": "Editörün notu."},
        headers=admin_auth,
    )
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    assert created.json()["color"] == "#5b4cf0"

    edited = client.patch(f"{ADMIN_C}/{cid}", json={"text": "Güncel not.", "author": "Yayın Kurulu"}, headers=admin_auth)
    assert edited.json()["text"] == "Güncel not." and edited.json()["author"] == "Yayın Kurulu"

    mine = client.post(COMMENTS, json={"book_slug": "1984", "text": "Üye yorumu"}, headers=ayse.auth).json()
    res = client.patch(f"{ADMIN_C}/{mine['id']}", json={"author": "Başkası"}, headers=admin_auth)
    assert res.status_code == 409
    assert client.patch(f"{ADMIN_C}/{mine['id']}", json={"text": "Düzeltildi"}, headers=admin_auth).status_code == 200

    assert client.delete(f"{ADMIN_C}/{cid}", headers=admin_auth).status_code == 204
    assert client.get(ADMIN_C, params={"book": "1984"}, headers=admin_auth).json()["total"] == 3


def test_admin_comment_validation(client: TestClient, content: Session, admin_auth) -> None:
    res = client.post(
        ADMIN_C,
        json={"book_slug": "1984", "author": "E", "color": "kirmizi", "icon": "ejderha", "text": "Not"},
        headers=admin_auth,
    )
    assert res.status_code == 422
    assert {d["loc"][-1] for d in res.json()["error"]["details"]} == {"author", "color", "icon"}


# --------------------------------------------------------------------------- tohum


def test_seed_is_idempotent_and_keeps_admin_edits(seeded: Session) -> None:
    from app.scripts.seed_content import load_seed, seed

    now = datetime(2026, 12, 16, 12, tzinfo=timezone.utc)
    first = seed(seeded, *load_seed(), now=now)
    assert len(first["added_questions"]) == 32 and len(first["added_comments"]) == 16
    assert first["missing_book"] == []

    q = seeded.scalars(select(QuizQuestion).where(QuizQuestion.seed_key == "1984-1")).one()
    assert q.correct_index == 1 and q.options[1] == "Winston Smith"
    q.text = "Yönetici düzenledi"
    seeded.commit()

    second = seed(seeded, *load_seed(), now=now)
    assert second["added_questions"] == [] and len(second["skipped_questions"]) == 32
    assert seeded.scalar(select(func.count(Comment.id))) == 16
    seeded.refresh(q)
    assert q.text == "Yönetici düzenledi"


def test_seed_dry_run_and_missing_books(session: Session) -> None:
    from app.scripts.seed_content import load_seed, seed

    report = seed(session, *load_seed(), dry_run=True)
    assert len(report["missing_book"]) == 48  # katalog boş
    assert session.scalar(select(func.count(QuizQuestion.id))) == 0


def test_seed_cli(db_url: str, seeded: Session, capsys) -> None:
    from app.scripts import seed_content

    assert seed_content.main(["--database-url", db_url, "--dry-run"]) == 0
    assert "32 soru eklenecek" in capsys.readouterr().out
    assert seed_content.main(["--database-url", db_url]) == 0
    assert seed_content.main(["--database-url", db_url]) == 0
    assert "32 soru zaten vardı" in capsys.readouterr().out
