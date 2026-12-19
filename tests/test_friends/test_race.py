"""Aynı anda gelen iki istek: benzersizlik kısıtı ikinci satırı durdurur.

Gerçek yarış koşulu testte kurulamaz; onun yerine ilk isteği normal gönderip
``_find_pair`` işlevini sonradan körleştiriyoruz. İkinci istek var olan kaydı
göremediği için satırı yazmaya çalışır, veritabanından ``IntegrityError`` alır
ve servisin kurtarma yolu çalışır.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.services import friends as svc
from tests.test_friends.conftest import Member


def send(client: TestClient, me: Member, username: str):
    return client.post("/api/v1/friends/requests", json={"username": username}, headers=me.auth)


@pytest.fixture
def cifti_bir_kez_gizle(monkeypatch: pytest.MonkeyPatch) -> Callable[[], None]:
    """Çağrıldıktan sonraki ilk ``_find_pair`` aramasını boş döndürür."""
    gercek = svc._find_pair

    def gizle() -> None:
        kullanildi = {"evet": False}

        def sahte(session, a, b):
            if not kullanildi["evet"]:
                kullanildi["evet"] = True
                return None
            return gercek(session, a, b)

        monkeypatch.setattr(svc, "_find_pair", sahte)

    return gizle


def test_ayni_anda_iki_istek_tek_arkadaslik_birakir(
    client: TestClient, ayse: Member, mert: Member, cifti_bir_kez_gizle: Callable[[], None]
) -> None:
    assert send(client, ayse, "mert").status_code == 201
    cifti_bir_kez_gizle()

    # İkinci istek kaydı göremediği için yazmayı dener; kısıt engeller ve
    # servis var olan kayda göre karar verir: karşılıklı istek → kabul.
    res = send(client, mert, "ayse")
    assert res.status_code == 201, res.text
    assert [f["username"] for f in res.json()["friends"]] == ["ayse"]

    data = client.get("/api/v1/friends", headers=ayse.auth).json()
    assert [f["username"] for f in data["friends"]] == ["mert"]
    assert data["incoming"] == [] and data["outgoing"] == []


def test_istekle_ayni_anda_gelen_engel_kaybolmaz(
    client: TestClient, ayse: Member, mert: Member, cifti_bir_kez_gizle: Callable[[], None]
) -> None:
    assert send(client, mert, "ayse").status_code == 201
    cifti_bir_kez_gizle()

    # Engelleme bekleyen isteği göremeden satır açmaya çalışır; kısıt engeller ve
    # servis var olan satırı engele çevirir.
    res = client.post("/api/v1/friends/blocks", json={"username": "mert"}, headers=ayse.auth)
    assert res.status_code == 201, res.text
    assert [b["username"] for b in res.json()["blocks"]] == ["mert"]
    assert client.get("/api/v1/friends", headers=mert.auth).json()["outgoing"] == []
