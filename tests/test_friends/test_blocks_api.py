"""Engelleme uçlarının testleri (docs/13 Bölüm 3 ve 4)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.test_friends.conftest import Member


def send(client: TestClient, me: Member, username: str):
    return client.post("/api/v1/friends/requests", json={"username": username}, headers=me.auth)


def block(client: TestClient, me: Member, username: str):
    return client.post("/api/v1/friends/blocks", json={"username": username}, headers=me.auth)


def blocks(client: TestClient, me: Member) -> list[dict]:
    res = client.get("/api/v1/friends/blocks", headers=me.auth)
    assert res.status_code == 200, res.text
    return res.json()["blocks"]


def deactivate(engine: Engine, username: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE users SET is_active = :aktif WHERE username = :ad"),
            {"aktif": False, "ad": username},
        )


def overview(client: TestClient, me: Member) -> dict:
    return client.get("/api/v1/friends", headers=me.auth).json()


def search(client: TestClient, me: Member, q: str) -> list[dict]:
    return client.get("/api/v1/friends/search", params={"q": q}, headers=me.auth).json()["results"]


class TestEngelleme:
    def test_engellenen_listede_gorunur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        res = block(client, ayse, "mert")
        assert res.status_code == 201, res.text
        assert [b["username"] for b in res.json()["blocks"]] == ["mert"]

    def test_engel_arkadasligi_dusurur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        send(client, mert, "ayse")
        block(client, ayse, "mert")
        assert overview(client, ayse)["friends"] == []
        assert overview(client, mert)["friends"] == []

    def test_engel_bekleyen_istegi_dusurur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, mert, "ayse")
        block(client, ayse, "mert")
        assert overview(client, ayse)["incoming"] == []
        assert overview(client, mert)["outgoing"] == []

    def test_engelliyken_istek_gonderilemez(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        res = send(client, ayse, "mert")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "request_blocked"

    def test_engellenen_de_istek_gonderemez(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        res = send(client, mert, "ayse")
        assert res.status_code == 409
        # Mesaj engeli kimin koyduğunu söylemez.
        assert "engel" not in res.json()["error"]["message"].lower()

    def test_ayni_okuru_iki_kez_engelleme(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        res = block(client, ayse, "mert")
        assert res.status_code == 409
        assert res.json()["error"]["code"] == "already_blocked"

    def test_kendini_engelleyemez(self, client: TestClient, ayse: Member) -> None:
        res = block(client, ayse, "ayse")
        assert res.status_code == 422
        assert res.json()["error"]["code"] == "self_friendship"

    def test_olmayan_kullanici_404(self, client: TestClient, ayse: Member) -> None:
        assert block(client, ayse, "kimseyok").status_code == 404


class TestEngelListesiVeGizlilik:
    def test_beni_engelleyeni_listemde_gormem(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        assert blocks(client, mert) == []

    def test_engelledigim_aramada_blocked_gorunur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        assert [h["relation"] for h in search(client, ayse, "mert")] == ["blocked"]

    def test_beni_engelleyen_aramada_cikmaz(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        assert search(client, mert, "ayse") == []

    def test_engel_listesinde_eposta_yok(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        assert set(blocks(client, ayse)[0]) == {
            "username",
            "display_name",
            "avatar_color",
            "avatar_icon",
            "created_at",
        }


class TestEngelKaldirma:
    def test_engeli_koyan_kaldirir(self, client: TestClient, ayse: Member, mert: Member) -> None:
        block(client, ayse, "mert")
        res = client.delete("/api/v1/friends/blocks/mert", headers=ayse.auth)
        assert res.status_code == 204
        assert blocks(client, ayse) == []

    def test_engel_kalkinca_istek_yeniden_gonderilebilir(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        client.delete("/api/v1/friends/blocks/mert", headers=ayse.auth)
        assert send(client, ayse, "mert").status_code == 201

    def test_engellenen_engeli_kaldiramaz(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        res = client.delete("/api/v1/friends/blocks/ayse", headers=mert.auth)
        assert res.status_code == 404
        assert res.json()["error"]["code"] == "block_not_found"

    def test_pasif_uyenin_engeli_kaldirilabilir(
        self, client: TestClient, engine: Engine, ayse: Member, mert: Member
    ) -> None:
        block(client, ayse, "mert")
        deactivate(engine, "mert")
        # Pasif üye engel listesinde durur; listede görünen engel kaldırılabilmeli.
        assert [b["username"] for b in blocks(client, ayse)] == ["mert"]
        res = client.delete("/api/v1/friends/blocks/mert", headers=ayse.auth)
        assert res.status_code == 204, res.text
        assert blocks(client, ayse) == []

    def test_engellemedigim_pasif_uye_yok_gibi_gorunur(
        self, client: TestClient, engine: Engine, ayse: Member, mert: Member
    ) -> None:
        deactivate(engine, "mert")
        pasif = client.delete("/api/v1/friends/blocks/mert", headers=ayse.auth)
        olmayan = client.delete("/api/v1/friends/blocks/kimseyok", headers=ayse.auth)
        # Yanıtlar aynı: pasif hesabın var olduğu anlaşılmaz.
        assert pasif.status_code == olmayan.status_code == 404
        assert pasif.json() == olmayan.json()

    def test_olmayan_engel_404(self, client: TestClient, ayse: Member, mert: Member) -> None:
        res = client.delete("/api/v1/friends/blocks/mert", headers=ayse.auth)
        assert res.status_code == 404

    def test_olmayan_kullanicinin_engeli_404(self, client: TestClient, ayse: Member) -> None:
        assert client.delete("/api/v1/friends/blocks/kimseyok", headers=ayse.auth).status_code == 404


def test_beni_engelleyeni_engellemeye_calisinca_409(
    client: TestClient, ayse: Member, mert: Member
) -> None:
    block(client, ayse, "mert")
    # Karşı tarafın engeli devralınmaz: sonuç ikimiz için de aynı (iletişim kapalı).
    res = block(client, mert, "ayse")
    assert res.status_code == 409
    error = res.json()["error"]
    # "Zaten engelledin" demek hem yanlış olurdu hem de engellendiğimi açıkça söylerdi.
    assert error["code"] == "request_blocked"
    assert "engel" not in error["message"].lower()
    # Ayşe'nin engeli olduğu gibi durur.
    assert [b["username"] for b in blocks(client, ayse)] == ["mert"]
