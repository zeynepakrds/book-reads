"""Üyelik uçları: kayıt, giriş, oturumlar, profil, şifre, yönetici oturumu, betik."""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import passwords, rules
from app.core.auth.tokens import token_hash
from app.db.users import User, UserSession
from app.scripts import users as users_script
from app.services import auth as svc

AUTH = "/api/v1/auth"
PW = "Kitap-kurdu 2026"


@pytest.fixture(autouse=True)
def _fast_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    """Testlerde daha hızlı (ama geçerli) scrypt parametresi."""
    monkeypatch.setattr(passwords, "HASH_N", 16384)


def register(c: TestClient, username: str = "beyza", email: str | None = None, **extra) -> dict:
    body = {
        "username": username,
        "email": email or f"{username}@example.com",
        "password": PW,
        "accept_terms": True,
        **extra,
    }
    r = c.post(f"{AUTH}/register", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def login(c: TestClient, identifier: str = "beyza", password: str = PW, **extra):
    return c.post(
        f"{AUTH}/login", json={"identifier": identifier, "password": password, **extra}
    )


def make_admin(session: Session, username: str = "beyza") -> None:
    svc.set_role(session, username, "admin")


# --------------------------------------------------------------------------- kayıt


def test_register_creates_user_and_session(client: TestClient, session: Session) -> None:
    data = register(client, "  Beyza ", email=" Beyza@Example.COM ")
    user, sess = data["user"], data["session"]
    assert user["username"] == "beyza" and user["email"] == "beyza@example.com"
    assert user["display_name"] == "beyza"
    assert (user["avatar_color"], user["avatar_icon"]) == (rules.DEFAULT_COLOR, rules.DEFAULT_ICON)
    assert user["role"] == "member"
    assert sess["kind"] == "member" and sess["persistent"] is True
    assert "password_hash" not in user

    row = session.scalar(select(User).where(User.username == "beyza"))
    assert row.password_hash.startswith("scrypt:16384:8:1:")
    stored = session.scalars(select(UserSession)).all()
    assert [s.token_hash for s in stored] == [token_hash(sess["token"])]  # anahtar saklanmaz

    me = client.get(f"{AUTH}/me", headers=bearer(sess["token"]))
    assert me.status_code == 200 and me.json()["username"] == "beyza"


@pytest.mark.parametrize(
    ("body", "fields"),
    [
        ({"username": "ab"}, {"username"}),
        ({"username": "admin"}, {"username"}),
        ({"email": "yanlis"}, {"email"}),
        ({"password": "123456789012"}, {"password"}),
        ({"password": "beyza-uzun-sifre"}, {"password"}),
        ({"accept_terms": False}, {"accept_terms"}),
        ({"username": "A..", "email": "x", "password": "k"}, {"username", "email", "password"}),
    ],
)
def test_register_validation(client: TestClient, body: dict, fields: set[str]) -> None:
    payload = {"username": "beyza", "email": "b@example.com", "password": PW, "accept_terms": True}
    r = client.post(f"{AUTH}/register", json={**payload, **body})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "validation_error"
    assert {d["loc"][-1] for d in err["details"]} == fields


def test_register_conflicts(client: TestClient) -> None:
    register(client, "beyza")
    r = client.post(
        f"{AUTH}/register",
        json={"username": "beyza", "email": "baska@example.com", "password": PW, "accept_terms": True},
    )
    assert (r.status_code, r.json()["error"]["code"]) == (409, "username_taken")
    r = client.post(
        f"{AUTH}/register",
        json={"username": "baska", "email": "BEYZA@example.com", "password": PW, "accept_terms": True},
    )
    assert (r.status_code, r.json()["error"]["code"]) == (409, "email_taken")


def test_register_rejects_unknown_fields(client: TestClient) -> None:
    r = client.post(
        f"{AUTH}/register",
        json={"username": "beyza", "email": "b@example.com", "password": PW,
              "accept_terms": True, "role": "admin"},
    )
    assert r.status_code == 422


def test_register_rate_limited_per_ip(client: TestClient) -> None:
    for i in range(rules.REGISTER_PER_IP):
        client.post(f"{AUTH}/register", json={"username": f"u{i}x", "email": "x", "password": "k",
                                              "accept_terms": True})
    r = client.post(f"{AUTH}/register", json={"username": "son", "email": "s@example.com",
                                              "password": PW, "accept_terms": True})
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "too_many_attempts"
    assert int(r.headers["retry-after"]) > 0


# --------------------------------------------------------------------------- giriş


def test_login_with_username_or_email(client: TestClient) -> None:
    register(client)
    for ident in ("beyza", "BEYZA@example.com", "  beyza  "):
        r = login(client, ident)
        assert r.status_code == 200, r.text
        assert r.json()["session"]["persistent"] is False
    r = login(client, remember=True)
    assert r.json()["session"]["persistent"] is True


def test_login_session_lifetimes(client: TestClient, session: Session) -> None:
    register(client)
    short = login(client).json()["session"]
    long = login(client, remember=True).json()["session"]
    rows = {s.token_hash: s for s in session.scalars(select(UserSession))}
    life = {
        k: svc.aware(rows[token_hash(v["token"])].expires_at)
        - svc.aware(rows[token_hash(v["token"])].created_at)
        for k, v in (("short", short), ("long", long))
    }
    assert life == {"short": rules.MEMBER_SHORT, "long": rules.MEMBER_REMEMBER}


def test_login_failures_are_uniform(client: TestClient) -> None:
    register(client)
    wrong_pw = login(client, password="yanlis-sifre-123")
    no_user = login(client, "kimse-yok")
    for r in (wrong_pw, no_user):
        assert r.status_code == 401
        assert r.json()["error"] == {
            "code": "invalid_credentials", "message": "Kullanıcı adı ya da şifre hatalı."
        }
    empty = login(client, "", "")
    assert empty.status_code == 422
    assert {d["loc"][-1] for d in empty.json()["error"]["details"]} == {"identifier", "password"}


def test_login_inactive_user_rejected(client: TestClient, session: Session) -> None:
    register(client)
    user = session.scalar(select(User))
    user.is_active = False
    session.commit()
    assert login(client).status_code == 401


def test_login_rate_limit_counts_only_failures(client: TestClient) -> None:
    register(client)
    for _ in range(rules.LOGIN_PER_IDENTIFIER - 1):
        assert login(client, password="yanlis-sifre-123").status_code == 401
    assert login(client).status_code == 200  # başarılı giriş sayaçları sıfırlar
    for _ in range(rules.LOGIN_PER_IDENTIFIER):
        login(client, password="yanlis-sifre-123")
    blocked = login(client)  # doğru şifre bile beklemeli
    assert blocked.status_code == 429
    assert "dakika sonra" in blocked.json()["error"]["message"]
    assert 0 < int(blocked.headers["retry-after"]) <= rules.LOGIN_WINDOW
    # başka bir hesap ayrı sayılır (IP sınırı 10'a henüz ulaşmadı)
    register(client, "okur2")
    assert login(client, "okur2").status_code == 200


def test_login_rate_limit_per_ip(client: TestClient) -> None:
    for i in range(rules.LOGIN_PER_IP):
        login(client, f"kimse{i}", "yanlis-sifre-123")
    assert login(client, "baska-biri", "yanlis-sifre-123").status_code == 429


# --------------------------------------------------------------------------- oturumlar


def test_logout_invalidates_token(client: TestClient) -> None:
    token = register(client)["session"]["token"]
    assert client.post(f"{AUTH}/logout", headers=bearer(token)).status_code == 204
    r = client.get(f"{AUTH}/me", headers=bearer(token))
    assert r.status_code == 401 and r.json()["error"]["code"] == "unauthorized"
    assert client.post(f"{AUTH}/logout", headers=bearer(token)).status_code == 401


@pytest.mark.parametrize("header", [None, "Bearer kisa", "Basic abc", "Bearer " + "A" * 43])
def test_me_requires_valid_token(client: TestClient, header: str | None) -> None:
    r = client.get(f"{AUTH}/me", headers={"Authorization": header} if header else {})
    assert r.status_code == 401


def test_expired_session_is_removed(client: TestClient, session: Session) -> None:
    token = register(client)["session"]["token"]
    row = session.get(UserSession, token_hash(token))
    row.expires_at = svc.utcnow() - timedelta(seconds=1)
    session.commit()
    assert client.get(f"{AUTH}/me", headers=bearer(token)).status_code == 401
    session.expire_all()
    assert session.get(UserSession, token_hash(token)) is None


def test_last_seen_is_refreshed_lazily(client: TestClient, session: Session) -> None:
    token = register(client)["session"]["token"]
    row = session.get(UserSession, token_hash(token))
    old = svc.utcnow() - timedelta(minutes=10)
    row.last_seen_at = old
    session.commit()
    client.get(f"{AUTH}/me", headers=bearer(token))
    session.expire_all()
    assert svc.aware(session.get(UserSession, token_hash(token)).last_seen_at) > old


def test_session_list_and_revoke_others(client: TestClient) -> None:
    first = register(client)["session"]["token"]
    second = login(client).json()["session"]["token"]
    r = client.get(f"{AUTH}/sessions", headers=bearer(second))
    items = r.json()["sessions"]
    assert len(items) == 2
    assert [i["current"] for i in items].count(True) == 1
    assert all(len(i["id"]) == 12 and "token" not in i for i in items)
    assert items[0]["user_agent"] == "testclient"

    r = client.delete(f"{AUTH}/sessions", headers=bearer(second))
    assert r.json() == {"revoked": 1}
    assert client.get(f"{AUTH}/me", headers=bearer(first)).status_code == 401
    assert client.get(f"{AUTH}/me", headers=bearer(second)).status_code == 200


def test_member_session_cap(client: TestClient, session: Session) -> None:
    tokens = [register(client)["session"]["token"]]
    tokens += [login(client).json()["session"]["token"] for _ in range(rules.MEMBER_MAX_SESSIONS)]
    assert session.query(UserSession).count() == rules.MEMBER_MAX_SESSIONS
    assert client.get(f"{AUTH}/me", headers=bearer(tokens[0])).status_code == 401  # en eski
    assert client.get(f"{AUTH}/me", headers=bearer(tokens[-1])).status_code == 200


# --------------------------------------------------------------------------- profil ve şifre


def test_update_profile(client: TestClient) -> None:
    token = register(client)["session"]["token"]
    r = client.patch(
        "/api/v1/users/me",
        headers=bearer(token),
        json={"display_name": "  Beyza   T. ", "avatar_color": "#f0476f", "avatar_icon": "panda"},
    )
    assert r.status_code == 200, r.text
    assert (r.json()["display_name"], r.json()["avatar_color"], r.json()["avatar_icon"]) == (
        "Beyza T.", "#f0476f", "panda"
    )
    bad = client.patch(
        "/api/v1/users/me",
        headers=bearer(token),
        json={"display_name": "<b>", "avatar_color": "#000000", "avatar_icon": "ejderha"},
    )
    assert bad.status_code == 422
    assert {d["loc"][-1] for d in bad.json()["error"]["details"]} == {
        "display_name", "avatar_color", "avatar_icon"
    }
    assert client.get(f"{AUTH}/me", headers=bearer(token)).json()["display_name"] == "Beyza T."
    assert client.patch("/api/v1/users/me", json={"role": "admin"},
                        headers=bearer(token)).status_code == 422


def test_change_password_revokes_other_sessions(client: TestClient) -> None:
    first = register(client)["session"]["token"]
    second = login(client).json()["session"]["token"]
    url = "/api/v1/users/me/password"
    wrong = client.post(url, headers=bearer(second),
                        json={"current_password": "yanlis", "new_password": "Yeni-guclu-sifre-1"})
    assert (wrong.status_code, wrong.json()["error"]["code"]) == (403, "invalid_credentials")
    weak = client.post(url, headers=bearer(second),
                       json={"current_password": PW, "new_password": "1234567890"})
    assert weak.status_code == 422
    ok = client.post(url, headers=bearer(second),
                     json={"current_password": PW, "new_password": "Yeni-guclu-sifre-1"})
    assert ok.status_code == 204
    assert client.get(f"{AUTH}/me", headers=bearer(first)).status_code == 401
    assert client.get(f"{AUTH}/me", headers=bearer(second)).status_code == 200
    assert login(client).status_code == 401
    assert login(client, password="Yeni-guclu-sifre-1").status_code == 200


# --------------------------------------------------------------------------- yönetici


def test_admin_login_requires_admin_role(client: TestClient, session: Session) -> None:
    member_token = register(client)["session"]["token"]
    r = client.post("/api/v1/admin/login", json={"identifier": "beyza", "password": PW})
    assert r.status_code == 401  # üye, yönetici girişi yapamaz (aynı hata metni)

    make_admin(session)
    r = client.post("/api/v1/admin/login",
                    json={"identifier": "beyza", "password": PW, "remember": True})
    assert r.status_code == 200
    data = r.json()
    assert data["session"]["kind"] == "admin" and data["session"]["persistent"] is False
    admin_token = data["session"]["token"]

    # oturumlar birbirine yetki vermez
    assert client.get("/api/v1/admin/me", headers=bearer(member_token)).status_code == 401
    assert client.get(f"{AUTH}/me", headers=bearer(admin_token)).status_code == 401
    assert client.get("/api/v1/admin/me", headers=bearer(admin_token)).json()["role"] == "admin"


def test_admin_session_can_manage_books(client: TestClient, session: Session) -> None:
    register(client)
    make_admin(session)
    token = client.post("/api/v1/admin/login",
                        json={"identifier": "beyza", "password": PW}).json()["session"]["token"]
    book = {"title": "Yeni Kitap", "authors": ["Ad Soyad"], "category": "ilham"}
    r = client.post("/api/v1/books", json=book, headers=bearer(token))
    assert r.status_code == 201, r.text
    # üye oturumu kitap ekleyemez
    member = login(client).json()["session"]["token"]
    r = client.post("/api/v1/books", json={**book, "title": "Başka"}, headers=bearer(member))
    assert r.status_code == 403


def test_admin_session_idle_timeout_and_role_removal(client: TestClient, session: Session) -> None:
    register(client)
    make_admin(session)
    login_body = {"identifier": "beyza", "password": PW}
    token = client.post("/api/v1/admin/login", json=login_body).json()["session"]["token"]
    row = session.get(UserSession, token_hash(token))
    row.last_seen_at = svc.utcnow() - rules.ADMIN_IDLE
    session.commit()
    assert client.get("/api/v1/admin/me", headers=bearer(token)).status_code == 401

    token = client.post("/api/v1/admin/login", json=login_body).json()["session"]["token"]
    svc.set_role(session, "beyza", "member")
    assert client.get("/api/v1/admin/me", headers=bearer(token)).status_code == 401
    assert client.post("/api/v1/admin/login", json=login_body).status_code == 401


def test_admin_logout(client: TestClient, session: Session) -> None:
    register(client)
    make_admin(session)
    token = client.post("/api/v1/admin/login",
                        json={"identifier": "beyza", "password": PW}).json()["session"]["token"]
    assert client.post("/api/v1/admin/logout", headers=bearer(token)).status_code == 204
    assert client.get("/api/v1/admin/me", headers=bearer(token)).status_code == 401


def test_admin_login_has_separate_rate_limit(client: TestClient, session: Session) -> None:
    register(client)
    make_admin(session)
    for _ in range(rules.LOGIN_PER_IDENTIFIER):
        client.post("/api/v1/admin/login", json={"identifier": "beyza", "password": "yanlis-1234"})
    assert client.post("/api/v1/admin/login",
                       json={"identifier": "beyza", "password": PW}).status_code == 429
    assert login(client).status_code == 200  # üye girişi ayrı sayılır


# --------------------------------------------------------------------------- betik


def _web_db(tmp_path: Path, users: list[dict]) -> Path:
    path = tmp_path / "ayrac-db.json"
    path.write_text(json.dumps({"version": 2, "users": users}), encoding="utf-8")
    return path


def test_set_role_script(session: Session, db_url: str, capsys) -> None:
    svc.register(session, username="okur", email="okur@example.com", password=PW)
    assert users_script.main(["--database-url", db_url, "set-role", "okur", "admin"]) == 0
    assert "rol = admin" in capsys.readouterr().out
    assert users_script.main(["--database-url", db_url, "set-role", "yok", "admin"]) == 2


def test_import_web_users(session: Session, db_url: str, tmp_path: Path, capsys) -> None:
    pw_hash = passwords.hash_password("Eski-web-sifresi 1")
    users = [
        {"id": "u-aaaaaaaaaaaa", "username": "eski", "email": "Eski@Example.com",
         "passwordHash": pw_hash, "displayName": "Eski Okur", "color": "#13a08f", "icon": "kus",
         "xp": 120, "streak": 3, "createdAt": 1_760_000_000_000, "lastLoginAt": None},
        {"id": "u-bbbbbbbbbbbb", "username": "renksiz", "email": "r@example.com",
         "passwordHash": pw_hash, "displayName": "<x>", "color": "#000000", "icon": "ejderha",
         "createdAt": 0},
        {"id": "u-cccccccccccc", "username": "Kötü Ad", "email": "k@example.com",
         "passwordHash": pw_hash},
        {"id": "u-dddddddddddd", "username": "bcrypt", "email": "b@example.com",
         "passwordHash": "$2b$..."},
    ]
    path = _web_db(tmp_path, users)
    assert users_script.main(["--database-url", db_url, "import-web", str(path), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("[deneme] Eklenen: 2, atlanan: 0, geçersiz: 2")
    assert session.query(User).count() == 0

    assert users_script.main(["--database-url", db_url, "import-web", str(path)]) == 0
    assert users_script.main(["--database-url", db_url, "import-web", str(path)]) == 0
    assert "Eklenen: 0, atlanan: 2" in capsys.readouterr().out.splitlines()[-3]

    eski = session.scalar(select(User).where(User.username == "eski"))
    assert (eski.email, eski.display_name, eski.avatar_color, eski.avatar_icon, eski.legacy_id) == (
        "eski@example.com", "Eski Okur", "#13a08f", "kus", "u-aaaaaaaaaaaa"
    )
    assert svc.aware(eski.created_at).year == 2025
    renksiz = session.scalar(select(User).where(User.username == "renksiz"))
    assert (renksiz.display_name, renksiz.avatar_color, renksiz.avatar_icon) == (
        "renksiz", rules.DEFAULT_COLOR, rules.DEFAULT_ICON
    )
    # şifre değişmeden taşındı: eski şifreyle giriş olur
    assert svc.authenticate(session, "eski@example.com", "Eski-web-sifresi 1") is not None


def test_import_web_rejects_bad_file(db_url: str, tmp_path: Path) -> None:
    path = tmp_path / "bos.json"
    path.write_text("[]", encoding="utf-8")
    assert users_script.main(["--database-url", db_url, "import-web", str(path)]) == 2
