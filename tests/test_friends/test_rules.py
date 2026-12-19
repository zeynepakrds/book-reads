"""Arkadaşlık kurallarının birim testleri (docs/13 Bölüm 3).

Bu testler veritabanı kurmaz: ``app.core.friends.rules`` saf işlevlerden oluşur.
"""

from __future__ import annotations

import uuid

import pytest

from app.core.friends import rules

A = uuid.UUID("00000000-0000-4000-8000-00000000000a")
B = uuid.UUID("00000000-0000-4000-8000-00000000000b")


class TestPairOf:
    def test_sirayi_kucukten_buyuge_dizer(self) -> None:
        assert rules.pair_of(A, B) == (A, B)

    def test_ters_verilse_de_ayni_sonuc(self) -> None:
        # Tek satır kuralının temeli: A→B ile B→A aynı çifte düşmeli.
        assert rules.pair_of(B, A) == rules.pair_of(A, B)

    def test_ayni_kimlik_ikilisi(self) -> None:
        assert rules.pair_of(A, A) == (A, A)


class TestOtherOf:
    @pytest.mark.parametrize(("me", "beklenen"), [(A, B), (B, A)])
    def test_karsi_taraf(self, me: uuid.UUID, beklenen: uuid.UUID) -> None:
        assert rules.other_of(A, B, me) == beklenen

    def test_uye_olmayan_kimlik_hata_verir(self) -> None:
        yabanci = uuid.uuid4()
        with pytest.raises(ValueError):
            rules.other_of(A, B, yabanci)


class TestRelationOf:
    def test_kayit_yoksa_none(self) -> None:
        assert rules.relation_of(None, None, None, A) == "none"

    def test_kabul_edilmis_ise_friend(self) -> None:
        assert rules.relation_of("accepted", A, None, A) == "friend"

    def test_gonderen_bensem_sent(self) -> None:
        assert rules.relation_of("pending", A, None, A) == "sent"

    def test_gonderen_karsi_taraf_ise_received(self) -> None:
        assert rules.relation_of("pending", B, None, A) == "received"

    def test_engelleyen_bensem_blocked(self) -> None:
        assert rules.relation_of("blocked", A, A, A) == "blocked"

    def test_beni_engelleyene_sizdirilmaz(self) -> None:
        # Karşı taraf engellemiş: bana "none" görünür, engel sızdırılmaz.
        assert rules.relation_of("blocked", B, B, A) == "none"


class TestSearchTerm:
    def test_bosluklari_atar_ve_kucuk_harfe_cevirir(self) -> None:
        assert rules.search_term("  AyŞe  ") == "ayşe"

    @pytest.mark.parametrize("terim", ["", "a", " b "])
    def test_cok_kisa_terim_none(self, terim: str) -> None:
        assert rules.search_term(terim) is None

    def test_cok_uzun_terim_none(self) -> None:
        assert rules.search_term("a" * (rules.SEARCH_MAX + 1)) is None

    def test_sinir_degerleri_kabul_edilir(self) -> None:
        assert rules.search_term("a" * rules.SEARCH_MIN) is not None
        assert rules.search_term("a" * rules.SEARCH_MAX) is not None


def test_sinirlar_web_ile_ayni() -> None:
    # web/lib/server/friends.ts içindeki MAX_FRIENDS / MAX_PENDING_OUT ile aynı.
    assert rules.MAX_FRIENDS == 200
    assert rules.MAX_PENDING_OUT == 30
