"""Arkadaşlık isteği uçlarının testleri (docs/13 Bölüm 4).

Gerçek HTTP istekleriyle çalışır: yönlendirme, yetki, doğrulama ve iş kuralları
birlikte sınanır.
"""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from tests.test_friends.conftest import Member


def send(client: TestClient, me: Member, username: str):
    return client.post("/api/v1/friends/requests", json={"username": username}, headers=me.auth)


def overview(client: TestClient, me: Member) -> dict:
    res = client.get("/api/v1/friends", headers=me.auth)
    assert res.status_code == 200, res.text
    return res.json()


def pending_id(client: TestClient, me: Member, *, incoming: bool = True) -> str:
    data = overview(client, me)
    return data["incoming" if incoming else "outgoing"][0]["friendship_id"]


class TestYetki:
    @pytest.mark.parametrize(
        ("method", "path"),
        [
            ("get", "/api/v1/friends"),
            ("get", "/api/v1/friends/search?q=ay"),
            ("post", "/api/v1/friends/requests"),
            ("get", "/api/v1/friends/blocks"),
        ],
    )
    def test_oturumsuz_erisim_401(self, client: TestClient, method: str, path: str) -> None:
        res = getattr(client, method)(path, **({"json": {"username": "ayse"}} if method == "post" else {}))
        assert res.status_code == 401
        assert res.json()["error"]["code"] == "unauthorized"

    def test_gecersiz_anahtar_401(self, client: TestClient, ayse: Member) -> None:
        res = client.get("/api/v1/friends", headers={"Authorization": "Bearer sahte-anahtar"})
        assert res.status_code == 401


class TestIstekGonderme:
    def test_istek_gonderilir_ve_iki_tarafta_gorunur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        res = send(client, ayse, "mert")
        assert res.status_code == 201, res.text

        gonderen = res.json()
        assert [r["username"] for r in gonderen["outgoing"]] == ["mert"]
        assert gonderen["friends"] == [] and gonderen["incoming"] == []

        alan = overview(client, mert)
        assert [r["username"] for r in alan["incoming"]] == ["ayse"]
        assert alan["outgoing"] == []

    def test_yanitta_eposta_ve_ic_kimlik_yok(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        istek = overview(client, mert)["incoming"][0]
        assert set(istek) == {
            "friendship_id",
            "username",
            "display_name",
            "avatar_color",
            "avatar_icon",
            "created_at",
        }

    def test_kullanici_adi_buyuk_harfle_de_bulunur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        assert send(client, ayse, "  MERT ").status_code == 201

    def test_olmayan_kullaniciya_404(self, client: TestClient, ayse: Member) -> None:
        res = send(client, ayse, "kimseyok")
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "user_not_found"

    def test_kendine_istek_422(self, client: TestClient, ayse: Member) -> None:
        res = send(client, ayse, "ayse")
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "self_friendship"

    def test_ayni_isteği_tekrar_409(self, client: TestClient, ayse: Member, mert: Member) -> None:
        send(client, ayse, "mert")
        res = send(client, ayse, "mert")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "request_already_sent"

    def test_karsilikli_istek_otomatik_kabul(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        res = send(client, mert, "ayse")
        assert res.status_code == 201

        for uye, karsi in ((ayse, "mert"), (mert, "ayse")):
            data = overview(client, uye)
            assert [f["username"] for f in data["friends"]] == [karsi]
            assert data["incoming"] == [] and data["outgoing"] == []

    def test_arkadasken_tekrar_istek_409(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        send(client, mert, "ayse")
        res = send(client, ayse, "mert")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "already_friends"

    def test_bos_govde_422(self, client: TestClient, ayse: Member) -> None:
        assert client.post("/api/v1/friends/requests", json={}, headers=ayse.auth).status_code == 422

    def test_fazladan_alan_reddedilir(self, client: TestClient, ayse: Member) -> None:
        res = client.post(
            "/api/v1/friends/requests",
            json={"username": "mert", "role": "admin"},
            headers=ayse.auth,
        )
        assert res.status_code == 422


class TestKabulVeRet:
    def test_alan_taraf_kabul_eder(self, client: TestClient, ayse: Member, mert: Member) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, mert)
        res = client.post(f"/api/v1/friends/requests/{fid}/accept", headers=mert.auth)
        assert res.status_code == 200
        assert [f["username"] for f in res.json()["friends"]] == ["ayse"]
        assert [f["username"] for f in overview(client, ayse)["friends"]] == ["mert"]

    def test_gonderen_kendi_istegini_kabul_edemez(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, ayse, incoming=False)
        res = client.post(f"/api/v1/friends/requests/{fid}/accept", headers=ayse.auth)
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "friend_request_not_found"

    def test_ucuncu_kisi_kabul_edemez(
        self, client: TestClient, ayse: Member, mert: Member, deniz: Member
    ) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, mert)
        # Yetkisizlik 403 değil 404 döner: kaydın varlığı sızdırılmaz.
        res = client.post(f"/api/v1/friends/requests/{fid}/accept", headers=deniz.auth)
        assert res.status_code == 404

    def test_ret_kaydi_siler(self, client: TestClient, ayse: Member, mert: Member) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, mert)
        res = client.post(f"/api/v1/friends/requests/{fid}/decline", headers=mert.auth)
        assert res.status_code == 200
        assert res.json() == {"friends": [], "incoming": [], "outgoing": []}
        assert overview(client, ayse)["outgoing"] == []

    def test_retten_sonra_yeniden_istek_gonderilebilir(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        client.post(
            f"/api/v1/friends/requests/{pending_id(client, mert)}/decline", headers=mert.auth
        )
        assert send(client, ayse, "mert").status_code == 201

    def test_kabul_edilmis_istek_tekrar_kabul_edilemez(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, mert)
        client.post(f"/api/v1/friends/requests/{fid}/accept", headers=mert.auth)
        res = client.post(f"/api/v1/friends/requests/{fid}/accept", headers=mert.auth)
        assert res.status_code == 404

    def test_olmayan_kayit_404(self, client: TestClient, ayse: Member) -> None:
        bos = "00000000-0000-4000-8000-000000000000"
        res = client.post(f"/api/v1/friends/requests/{bos}/accept", headers=ayse.auth)
        assert res.status_code == 404

    def test_gecersiz_kimlik_bicimi_422(self, client: TestClient, ayse: Member) -> None:
        res = client.post("/api/v1/friends/requests/abc/accept", headers=ayse.auth)
        assert res.status_code == 422


class TestGeriCekmeVeCikarma:
    def test_gonderen_istegi_geri_ceker(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, ayse, incoming=False)
        res = client.delete(f"/api/v1/friends/requests/{fid}", headers=ayse.auth)
        assert res.status_code == 204
        assert overview(client, mert)["incoming"] == []

    def test_alan_taraf_geri_cekemez(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, mert)
        res = client.delete(f"/api/v1/friends/requests/{fid}", headers=mert.auth)
        assert res.status_code == 404

    def test_arkadasliktan_cikma_iki_taraftan_da_yapilir(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        send(client, mert, "ayse")
        fid = overview(client, mert)["friends"][0]["friendship_id"]
        assert client.delete(f"/api/v1/friends/{fid}", headers=mert.auth).status_code == 204
        assert overview(client, ayse)["friends"] == []

    def test_bekleyen_istek_arkadaslik_olarak_silinemez(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        fid = pending_id(client, mert)
        res = client.delete(f"/api/v1/friends/{fid}", headers=mert.auth)
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "friendship_not_found"


class TestSiralama:
    def test_arkadaslar_gorunen_ada_gore_siralanir(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("cem", "ali", "berk"):
            uye = member_factory(ad)
            send(client, ben, ad)
            send(client, uye, "ben")
        assert [f["username"] for f in overview(client, ben)["friends"]] == ["ali", "berk", "cem"]

    def test_istekler_en_yeniden_eskiye_siralanir(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for ad in ("ali", "berk", "cem"):
            send(client, member_factory(ad), "ben")
        gelen = [r["username"] for r in overview(client, ben)["incoming"]]
        assert gelen == ["cem", "berk", "ali"]
