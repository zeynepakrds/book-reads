"""Quiz ve yorum testleri için donanım.

Veritabanı ve uygulama donanımı kitap/üyelik testleriyle aynıdır (SQLite varsayılan,
``TEST_DATABASE_URL`` tanımlıysa PostgreSQL). Ek olarak:

* ``content``: web'in 8 kitabı + 32 soru + 16 yorum (``app/scripts/seed_*``).
* ``clock``: quiz uçlarının saatini elle ilerletmeye yarar.
* ``admin_auth``: ``users.role = admin`` olan bir üyenin yönetici oturumu.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.auth import passwords
from app.db.users import User
from tests.test_books.conftest import *  # noqa: F403  (veritabanı ve uygulama donanımı)
from tests.test_books.conftest import _pg_engine  # noqa: F401  (``*`` alt çizgiyle başlayanı almaz)
from tests.test_friends.conftest import PASSWORD, Member, member_factory  # noqa: F401


@pytest.fixture(autouse=True)
def _fast_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passwords, "HASH_N", 16384)


@pytest.fixture
def content(seeded: Session) -> Session:
    from app.scripts.seed_content import load_seed, seed

    seed(seeded, *load_seed())
    return seeded


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> Clock:
    c = Clock()
    monkeypatch.setattr("app.api.content.utcnow", c)
    return c


@pytest.fixture
def ayse(member_factory: Callable[[str], Member]) -> Member:  # noqa: F811
    return member_factory("ayse")


@pytest.fixture
def admin_auth(client: TestClient, session: Session, member_factory) -> dict[str, str]:  # noqa: F811
    member_factory("editor.beyza")
    session.execute(update(User).where(User.username == "editor.beyza").values(role="admin"))
    session.commit()
    res = client.post("/api/v1/admin/login", json={"identifier": "editor.beyza", "password": PASSWORD})
    assert res.status_code == 200, res.text
    return {"Authorization": f"Bearer {res.json()['session']['token']}"}
