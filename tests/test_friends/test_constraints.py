"""Veritabanı kısıtlarının testleri (docs/13 Bölüm 2).

Kurallar yalnızca uygulama kodunda değil, veritabanında da vardır. Burada
kısıtlar ham SQL ile sınanır: uygulama kodu atlansa bile bozuk satır yazılamaz.
Testler hem SQLite hem PostgreSQL'de çalışır.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from tests.test_friends.conftest import Member

INSERT = text(
    "INSERT INTO friendships"
    " (id, user_low_id, user_high_id, requester_id, status, blocked_by_id, created_at)"
    " VALUES (:id, :low, :high, :requester, :status, :blocked_by, CURRENT_TIMESTAMP)"
)


def as_id(engine: Engine, value: str) -> str | uuid.UUID:
    """SQLite ``Uuid`` sütununu tireli metinle değil hex ile tutar."""
    return uuid.UUID(value) if engine.dialect.name == "postgresql" else uuid.UUID(value).hex


def insert(engine: Engine, **kwargs) -> None:
    with engine.begin() as conn:
        conn.execute(INSERT, {"blocked_by": None, "status": "pending", **kwargs})


@pytest.fixture
def ids(engine: Engine, ayse: Member, mert: Member) -> tuple:
    """Çiftin sıralı kimlikleri: ``(küçük, büyük)``."""
    a, m = as_id(engine, ayse.user_id), as_id(engine, mert.user_id)
    return (a, m) if str(a) < str(m) else (m, a)


def test_dogru_satir_yazilabilir(engine: Engine, ids: tuple) -> None:
    low, high = ids
    insert(engine, id=uuid.uuid4().hex, low=low, high=high, requester=low)


def test_ayni_cift_iki_kez_yazilamaz(engine: Engine, ids: tuple) -> None:
    low, high = ids
    insert(engine, id=uuid.uuid4().hex, low=low, high=high, requester=low)
    with pytest.raises(IntegrityError):
        insert(engine, id=uuid.uuid4().hex, low=low, high=high, requester=high)


def test_ters_sirali_cift_yazilamaz(engine: Engine, ids: tuple) -> None:
    # A→B ve B→A'nın ayrı satır olmasını engelleyen kısıt.
    low, high = ids
    with pytest.raises(IntegrityError):
        insert(engine, id=uuid.uuid4().hex, low=high, high=low, requester=low)


def test_bilinmeyen_durum_yazilamaz(engine: Engine, ids: tuple) -> None:
    low, high = ids
    with pytest.raises(IntegrityError):
        insert(engine, id=uuid.uuid4().hex, low=low, high=high, requester=low, status="silindi")


def test_gonderen_ciftin_disinda_olamaz(engine: Engine, ids: tuple, deniz: Member) -> None:
    low, high = ids
    with pytest.raises(IntegrityError):
        insert(
            engine,
            id=uuid.uuid4().hex,
            low=low,
            high=high,
            requester=as_id(engine, deniz.user_id),
        )


def test_engel_sahibi_olmadan_blocked_yazilamaz(engine: Engine, ids: tuple) -> None:
    low, high = ids
    with pytest.raises(IntegrityError):
        insert(engine, id=uuid.uuid4().hex, low=low, high=high, requester=low, status="blocked")


def test_engel_sahibi_ciftin_disinda_olamaz(
    engine: Engine, ids: tuple, deniz: Member
) -> None:
    low, high = ids
    with pytest.raises(IntegrityError):
        insert(
            engine,
            id=uuid.uuid4().hex,
            low=low,
            high=high,
            requester=low,
            status="blocked",
            blocked_by=as_id(engine, deniz.user_id),
        )


def test_engel_disinda_blocked_by_dolu_olamaz(engine: Engine, ids: tuple) -> None:
    low, high = ids
    with pytest.raises(IntegrityError):
        insert(
            engine,
            id=uuid.uuid4().hex,
            low=low,
            high=high,
            requester=low,
            status="accepted",
            blocked_by=low,
        )


def test_olmayan_kullanici_yabanci_anahtari_bozar(engine: Engine, ids: tuple) -> None:
    low, _ = ids
    yok = uuid.uuid4().hex
    with pytest.raises(IntegrityError):
        insert(engine, id=uuid.uuid4().hex, low=low, high=yok, requester=low)


def test_kullanici_silinince_kayit_da_silinir(engine: Engine, ids: tuple) -> None:
    low, high = ids
    insert(engine, id=uuid.uuid4().hex, low=low, high=high, requester=low)
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM user_sessions WHERE user_id = :id"), {"id": low})
        conn.execute(text("DELETE FROM users WHERE id = :id"), {"id": low})
        kalan = conn.execute(text("SELECT COUNT(*) FROM friendships")).scalar_one()
    assert kalan == 0
