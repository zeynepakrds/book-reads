"""``app.scripts.import_web_data``: web'in JSON deposunun backend'e taşınması."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.auth.passwords import hash_password
from app.db.content import Comment, QuizQuestion
from app.db.friends import Friendship
from app.db.models import Book
from app.db.users import User
from app.scripts.import_web_data import import_web_data, main

PW = "Okumak-Guzeldir-2026"


def web_data() -> dict:
    hashed = hash_password(PW)
    user = {
        "id": "u-aaaaaaaaaaaa", "username": "selin", "email": "selin@ornek.test", "passwordHash": hashed,
        "displayName": "Selin Ö.", "color": "#f0476f", "icon": "kus", "xp": 900, "createdAt": 1_765_000_000_000,
    }
    other = {**user, "id": "u-bbbbbbbbbbbb", "username": "emre", "email": "emre@ornek.test", "displayName": "Emre"}
    book = {
        "slug": "yeni-kitap", "title": "Yeni Kitap", "author": "Ad Soyad", "year": 2001, "category": "ilham",
        "pages": 120, "readMinutes": 4, "difficulty": 1, "color": "#13a08f", "ink": "#ffffff", "pattern": "dots",
        "tagline": "Web'de yöneticinin eklediği kitap.", "summary": ["Bir paragraf özet metni burada duruyor, yeterince uzun."],
        "ideas": [{"title": "Fikir", "text": "Açıklama"}],
    }
    return {
        "version": 3,
        "books": [book, {"slug": "1984", "title": "Başka başlık"}],
        "questions": [
            {"id": "yeni-kitap-s1", "bookSlug": "yeni-kitap", "text": "Kitabın yazarı kimdir?",
             "options": ["Ad Soyad", "Biri", "Öteki", "Hiçbiri"], "correct": 0, "explanation": "Kapakta yazıyor."},
            {"id": "bozuk", "bookSlug": "yeni-kitap", "text": "?", "options": ["a"], "correct": 9, "explanation": ""},
        ],
        "comments": [
            {"id": "y-111111111111", "bookSlug": "1984", "author": "Selin Ö.", "color": "#f0476f", "text": "Üye yorumu.",
             "createdAt": "2026-11-01T10:00:00.000Z", "likes": 0, "userId": "u-aaaaaaaaaaaa"},
            {"id": "c1", "bookSlug": "1984", "author": "Elif Kaya", "color": "#f0476f", "icon": "kedi",
             "text": "Örnek yorum.", "createdAt": "2026-11-01T09:00:00.000Z", "likes": 12},
            {"id": "y-222222222222", "bookSlug": "1984", "text": "Sahibi yok", "userId": "u-yok"},
        ],
        "friendships": [
            {"id": "f-1", "userLowId": "u-aaaaaaaaaaaa", "userHighId": "u-bbbbbbbbbbbb",
             "requesterId": "u-aaaaaaaaaaaa", "status": "accepted", "createdAt": 1_765_000_000_000,
             "respondedAt": 1_765_000_100_000},
        ],
        "users": [user, other],
        "sessions": [], "audit": [], "userSessions": [], "quizAttempts": [], "activity": [],
    }


def test_everything_is_imported_once(seeded: Session) -> None:
    report = import_web_data(seeded, web_data())
    assert report["users"]["added"] == ["selin", "emre"]
    assert report["books"]["added"] == ["yeni-kitap"] and report["books"]["skipped"] == ["1984"]
    assert report["questions"]["added"] == ["yeni-kitap-s1"] and len(report["questions"]["invalid"]) == 1
    assert report["comments"]["added"] == ["y-111111111111", "c1"]
    assert report["comments"]["invalid"] == ["y-222222222222: Yorumun sahibi aktarılmamış."]
    assert report["friendships"]["added"] == ["f-1"]

    selin = seeded.scalars(select(User).where(User.username == "selin")).one()
    assert selin.legacy_id == "u-aaaaaaaaaaaa"
    member_comment = seeded.scalars(select(Comment).where(Comment.seed_key == "y-111111111111")).one()
    assert member_comment.user_id == selin.id
    assert seeded.scalars(select(Friendship)).one().status == "accepted"
    assert seeded.scalar(select(Book.page_count).where(Book.slug == "yeni-kitap")) == 120

    again = import_web_data(seeded, web_data())
    assert all(not part["added"] for part in again.values())
    assert seeded.scalar(select(func.count(QuizQuestion.id))) == 1


def test_imported_member_can_log_in_with_the_old_password(client: TestClient, seeded: Session) -> None:
    import_web_data(seeded, web_data())
    res = client.post("/api/v1/auth/login", json={"identifier": "selin", "password": PW})
    assert res.status_code == 200, res.text
    me = client.get("/api/v1/gamification/me", headers={"Authorization": f"Bearer {res.json()['session']['token']}"})
    assert me.json()["total_xp"] == 0  # oyun verisi taşınmaz


def test_dry_run_writes_nothing(seeded: Session) -> None:
    report = import_web_data(seeded, web_data(), dry_run=True)
    assert report["users"]["added"] == ["selin", "emre"]
    assert seeded.scalar(select(func.count(User.id))) == 0
    assert seeded.scalar(select(func.count(Book.id)).where(Book.slug == "yeni-kitap")) == 0


def test_dry_run_report_matches_real_import(seeded: Session) -> None:
    """Deneme raporu, eklenecek üye ve kitaplara bağlı soru/yorum/arkadaşlıkları da saymalı."""
    planned = import_web_data(seeded, web_data(), dry_run=True)
    assert planned["questions"]["added"] == ["yeni-kitap-s1"]
    assert planned["friendships"]["added"] == ["f-1"]
    assert seeded.scalar(select(func.count(User.id))) == 0
    real = import_web_data(seeded, web_data())
    assert planned == real


def test_wrong_file_version(session: Session) -> None:
    with pytest.raises(ValueError):
        import_web_data(session, {"version": 2})


def test_cli(tmp_path: Path, db_url: str, seeded: Session, capsys) -> None:
    file = tmp_path / "ayrac-db.json"
    file.write_text(json.dumps(web_data()), encoding="utf-8")
    assert main([str(file), "--database-url", db_url, "--dry-run"]) == 0
    assert "users: 2 aktarılacak" in capsys.readouterr().out
    assert main([str(file), "--database-url", db_url]) == 0
    out = capsys.readouterr().out
    assert "books: 1 aktarıldı, 1 zaten vardı" in out
    assert "XP, seri ve rozetler taşınmaz" in out
