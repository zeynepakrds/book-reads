"""Arkadaşlık testleri için donanım.

Veritabanı donanımı kitap/üyelik testleriyle aynıdır (SQLite varsayılan,
``TEST_DATABASE_URL`` tanımlıysa PostgreSQL). Buraya ek olarak, oturum açmış
üyeler üreten ``member_factory`` donanımı vardır.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.core.rate_limit import SlidingWindowLimiter

from tests.test_books.conftest import *  # noqa: F401,F403  (veritabanı ve uygulama donanımı)
from tests.test_books.conftest import _pg_engine  # noqa: F401  (``*`` alt çizgiyle başlayanı almaz)

PASSWORD = "Okumak-Guzeldir-2026"


@dataclass
class Member:
    """Testlerde kullanılan, oturumu açık bir üye."""

    username: str
    user_id: str
    token: str

    @property
    def auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


@pytest.fixture
def member_factory(client: TestClient, engine: Engine) -> Iterator[Callable[[str], Member]]:
    """Verilen kullanıcı adıyla üye oluşturur ve oturumunu açar.

    Test bitince arkadaşlık kayıtlarını siler: PostgreSQL'de veritabanı testler
    arasında paylaşıldığı için (bkz. ``tests/test_books/conftest.py``) kalan
    satırlar sonraki testi etkilerdi.

    Kayıt hız sınırı kapatılır: bazı testler onlarca üye oluşturur ve sınır
    (saatte 10 kayıt/IP) burada sınanan davranışın parçası değildir; kendi
    testleri ``tests/test_books/test_auth_api.py`` içindedir.
    """
    client.app.state.login_limiters.register_ip = SlidingWindowLimiter(0, 60)

    def make(username: str) -> Member:
        body = {
            "username": username,
            "email": f"{username}@ornek.test",
            "password": PASSWORD,
            "accept_terms": True,
        }
        res = client.post("/api/v1/auth/register", json=body)
        assert res.status_code == 201, res.text
        data = res.json()
        return Member(
            username=username, user_id=data["user"]["id"], token=data["session"]["token"]
        )

    yield make
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM friendships"))


@pytest.fixture
def ayse(member_factory: Callable[[str], Member]) -> Member:
    return member_factory("ayse")


@pytest.fixture
def mert(member_factory: Callable[[str], Member]) -> Member:
    return member_factory("mert")


@pytest.fixture
def deniz(member_factory: Callable[[str], Member]) -> Member:
    return member_factory("deniz")


def friendship_rows(session: Session) -> list[tuple]:
    """Ham satırlar: kısıt testlerinde kullanılır."""
    return list(
        session.execute(
            text("SELECT user_low_id, user_high_id, requester_id, status FROM friendships")
        )
    )
