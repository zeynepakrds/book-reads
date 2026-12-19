"""Arkadaş ve bekleyen istek sınırlarının testleri (docs/13 Bölüm 3).

Sınırlar testte küçültülür: 200 arkadaş kurmak testi gereksiz yere yavaşlatır,
sınanan davranış sayının kendisi değil sınıra ulaşıldığında ne olduğudur.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.friends.rules import REQUEST_WINDOW, REQUESTS_PER_HOUR
from app.core.rate_limit import SlidingWindowLimiter
from app.services import friends as svc
from tests.test_friends.conftest import Member


def send(client: TestClient, me: Member, username: str):
    return client.post("/api/v1/friends/requests", json={"username": username}, headers=me.auth)


def befriend(client: TestClient, a: Member, b: Member) -> None:
    send(client, a, b.username)
    send(client, b, a.username)


@pytest.fixture
def kucuk_sinirlar(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "MAX_FRIENDS", 2)
    monkeypatch.setattr(svc, "MAX_PENDING_OUT", 2)


@pytest.mark.usefixtures("kucuk_sinirlar")
class TestArkadasSiniri:
    def test_sinira_ulasinca_yeni_arkadas_eklenemez(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("ali", "berk"):
            befriend(client, ben, member_factory(ad))
        member_factory("cem")

        res = send(client, ben, "cem")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "friend_limit_reached"

    def test_karsi_tarafin_sinirina_da_bakilir(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        dolu = member_factory("dolu")
        for ad in ("ali", "berk"):
            befriend(client, dolu, member_factory(ad))

        yeni = member_factory("yeni")
        res = send(client, yeni, "dolu")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "friend_limit_reached"

    def test_sinirdayken_gelen_istek_kabul_edilemez(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        cem = member_factory("cem")
        # Önce istek gelsin, sonra sınır dolsun: kabul anında da kontrol şart.
        send(client, cem, "ben")
        for ad in ("ali", "berk"):
            befriend(client, ben, member_factory(ad))

        gelen = client.get("/api/v1/friends", headers=ben.auth).json()["incoming"][0]
        res = client.post(
            f"/api/v1/friends/requests/{gelen['friendship_id']}/accept", headers=ben.auth
        )
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "friend_limit_reached"

    def test_arkadaslıktan_cikinca_yer_acilir(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("ali", "berk"):
            befriend(client, ben, member_factory(ad))
        member_factory("cem")

        fid = client.get("/api/v1/friends", headers=ben.auth).json()["friends"][0][
            "friendship_id"
        ]
        assert client.delete(f"/api/v1/friends/{fid}", headers=ben.auth).status_code == 204
        assert send(client, ben, "cem").status_code == 201


@pytest.mark.usefixtures("kucuk_sinirlar")
class TestBekleyenIstekSiniri:
    def test_cok_fazla_bekleyen_istek_429(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("ali", "berk", "cem"):
            member_factory(ad)
        send(client, ben, "ali")
        send(client, ben, "berk")

        res = send(client, ben, "cem")
        assert res.status_code == 429
        assert res.json()["error"]["code"] == "pending_limit_reached"

    def test_gelen_istekler_sinira_sayilmaz(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("ali", "berk"):
            send(client, member_factory(ad), "ben")
        hedef = member_factory("cem")

        assert send(client, ben, hedef.username).status_code == 201

    def test_istek_geri_cekilince_yer_acilir(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("ali", "berk", "cem"):
            member_factory(ad)
        send(client, ben, "ali")
        send(client, ben, "berk")

        fid = client.get("/api/v1/friends", headers=ben.auth).json()["outgoing"][0][
            "friendship_id"
        ]
        assert client.delete(f"/api/v1/friends/requests/{fid}", headers=ben.auth).status_code == 204
        assert send(client, ben, "cem").status_code == 201


class TestSaatlikIstekSiniri:
    """Web'deki ``arkadas-istek`` sınırının karşılığı: üye başına saatte 20 istek."""

    def test_varsayilan_saatte_yirmi(self, client: TestClient) -> None:
        limiter = client.app.state.friend_request_limiter
        assert (REQUESTS_PER_HOUR, REQUEST_WINDOW) == (20, 3600)
        assert (limiter.limit, limiter.window) == (REQUESTS_PER_HOUR, REQUEST_WINDOW)

    def test_sinir_asilinca_429_ve_retry_after(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        client.app.state.friend_request_limiter = SlidingWindowLimiter(2, 3600)
        ben = member_factory("ben")
        for ad in ("ali", "berk", "cem"):
            member_factory(ad)
        assert send(client, ben, "ali").status_code == 201
        assert send(client, ben, "berk").status_code == 201

        res = send(client, ben, "cem")
        assert res.status_code == 429
        assert res.json()["error"]["code"] == "too_many_attempts"
        assert 0 < int(res.headers["Retry-After"]) <= 3600
        # Sınıra takılan istek kaydedilmez.
        outgoing = client.get("/api/v1/friends", headers=ben.auth).json()["outgoing"]
        assert {r["username"] for r in outgoing} == {"ali", "berk"}

    def test_olmayan_kullanici_denemeleri_de_sayilir(
        self, client: TestClient, ayse: Member
    ) -> None:
        # Sınır aynı zamanda kullanıcı adı taramasını yavaşlatır.
        client.app.state.friend_request_limiter = SlidingWindowLimiter(1, 3600)
        assert send(client, ayse, "kimseyok").status_code == 404
        assert send(client, ayse, "kimseyok2").status_code == 429

    def test_sinir_uye_basinadir(
        self, client: TestClient, ayse: Member, mert: Member, deniz: Member
    ) -> None:
        client.app.state.friend_request_limiter = SlidingWindowLimiter(1, 3600)
        assert send(client, ayse, "deniz").status_code == 201
        assert send(client, ayse, "mert").status_code == 429
        assert send(client, mert, "deniz").status_code == 201
