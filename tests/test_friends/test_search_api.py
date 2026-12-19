"""Kullanıcı arama ucunun testleri (docs/13 Bölüm 4.2)."""

from __future__ import annotations

from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient

from app.core.friends.rules import SEARCH_LIMIT
from tests.test_friends.conftest import Member


def search(client: TestClient, me: Member, q: str) -> list[dict]:
    res = client.get("/api/v1/friends/search", params={"q": q}, headers=me.auth)
    assert res.status_code == 200, res.text
    return res.json()["results"]


def send(client: TestClient, me: Member, username: str):
    return client.post("/api/v1/friends/requests", json={"username": username}, headers=me.auth)


class TestArama:
    def test_kullanici_adinin_basina_gore_bulur(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        assert [h["username"] for h in search(client, ayse, "me")] == ["mert"]

    def test_buyuk_harf_ve_bosluk_onemsiz(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        assert [h["username"] for h in search(client, ayse, "  MER ")] == ["mert"]

    def test_kendimi_bulmam(self, client: TestClient, ayse: Member) -> None:
        assert search(client, ayse, "ayse") == []

    def test_ortadan_eslesme_yok(self, client: TestClient, ayse: Member, mert: Member) -> None:
        # "ert" mert'in ortasında; yalnızca baş harfler eşleşmeli.
        assert search(client, ayse, "ert") == []

    @pytest.mark.parametrize("terim", ["", "a", "   "])
    def test_cok_kisa_terim_bos_liste(self, client: TestClient, ayse: Member, terim: str) -> None:
        # Hata değil boş liste: kullanıcı yazarken her tuşta hata görmemeli.
        assert search(client, ayse, terim) == []

    def test_cok_uzun_terim_bos_liste(self, client: TestClient, ayse: Member) -> None:
        assert search(client, ayse, "a" * 21) == []

    def test_cok_uzun_sorgu_422(self, client: TestClient, ayse: Member) -> None:
        res = client.get("/api/v1/friends/search", params={"q": "a" * 61}, headers=ayse.auth)
        assert res.status_code == 422

    def test_tam_eslesme_en_ustte(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        member_factory("alici")
        member_factory("ali")
        assert [h["username"] for h in search(client, ben, "ali")] == ["ali", "alici"]

    def test_en_fazla_sekiz_sonuc(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        ben = member_factory("ben")
        for i in range(SEARCH_LIMIT + 3):
            member_factory(f"okur{i}")
        assert len(search(client, ben, "okur")) == SEARCH_LIMIT

    def test_alt_cizgi_joker_degildir(
        self, client: TestClient, member_factory: Callable[[str], Member]
    ) -> None:
        # SQL'de LIKE içindeki "_" herhangi bir karakterle eşleşir; aramada ise
        # kullanıcı adının gerçek bir karakteridir.
        ben = member_factory("ben")
        member_factory("a_bir")
        member_factory("axbir")
        assert [h["username"] for h in search(client, ben, "a_b")] == ["a_bir"]

    def test_yuzde_isareti_joker_degildir(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        assert search(client, ayse, "%%") == []

    def test_sonucta_eposta_yok(self, client: TestClient, ayse: Member, mert: Member) -> None:
        hit = search(client, ayse, "mert")[0]
        assert set(hit) == {"username", "display_name", "avatar_color", "avatar_icon", "relation"}


class TestIliskiDurumu:
    def test_kayit_yoksa_none(self, client: TestClient, ayse: Member, mert: Member) -> None:
        assert search(client, ayse, "mert")[0]["relation"] == "none"

    def test_gonderen_icin_sent_alan_icin_received(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        assert search(client, ayse, "mert")[0]["relation"] == "sent"
        assert search(client, mert, "ayse")[0]["relation"] == "received"

    def test_arkadaslar_icin_friend(
        self, client: TestClient, ayse: Member, mert: Member
    ) -> None:
        send(client, ayse, "mert")
        send(client, mert, "ayse")
        assert search(client, ayse, "mert")[0]["relation"] == "friend"
