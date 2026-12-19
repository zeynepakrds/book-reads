"""Slug, ISBN ve Türkçe metin yardımcıları."""

from __future__ import annotations

import pytest

from app.core.books import isbn
from app.core.books.slug import is_valid_slug, slugify, unique_slug
from app.core.books.text import clean_text, fold, sort_key, strip_html, tr_lower

# --------------------------------------------------------------------------- slug


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("Suç ve Ceza", "suc-ve-ceza"),
        ("İnce Memed", "ince-memed"),
        ("IŞIK", "isik"),
        ("Kürk Mantolu Madonna", "kurk-mantolu-madonna"),
        ("Hayvan Çiftliği", "hayvan-ciftligi"),
        ("1984", "1984"),
        ("Saint-Exupéry: Küçük Prens!", "saint-exupery-kucuk-prens"),
        ("  --Âşık  Veysel--  ", "asik-veysel"),
        ("!!!", ""),
    ],
)
def test_slugify(title: str, expected: str) -> None:
    assert slugify(title) == expected


def test_slugify_does_not_cut_words() -> None:
    title = "bir " * 30  # 120 karakter
    s = slugify(title, max_length=20)
    assert s == "bir-bir-bir-bir-bir"
    assert len(s) <= 20 and not s.endswith("-")


def test_slugify_hard_cut_when_no_dash() -> None:
    assert slugify("a" * 100, max_length=10) == "a" * 10


def test_unique_slug_appends_suffix() -> None:
    taken = {"sefiller", "sefiller-2"}
    assert unique_slug("Sefiller", taken.__contains__, fallback_id="x") == "sefiller-3"


def test_unique_slug_fallback_for_symbol_title() -> None:
    assert unique_slug("???", lambda s: False, fallback_id="AB12cd34ef") == "kitap-ab12cd34"


def test_unique_slug_suffix_respects_max_length() -> None:
    base = slugify("x" * 60)
    s = unique_slug("x" * 60, {base}.__contains__, fallback_id="x")
    assert len(s) <= 60 and s.endswith("-2")


@pytest.mark.parametrize(
    ("value", "ok"),
    [("suc-ve-ceza", True), ("1984", True), ("Suc", False), ("a--b", False), ("-a", False), ("", False)],
)
def test_is_valid_slug(value: str, ok: bool) -> None:
    assert is_valid_slug(value) is ok


# --------------------------------------------------------------------------- metin


def test_tr_lower_handles_dotted_and_dotless_i() -> None:
    assert tr_lower("IŞIK İzmir") == "ışık izmir"


def test_fold_ignores_case_and_accents() -> None:
    assert fold("İNCE Memed") == fold("ince memed") == "ince memed"
    assert fold("KÜRK") == "kurk"
    assert fold("Exupéry") == "exupery"
    assert fold("ışık") == fold("IŞIK") == "isik"


def test_sort_key_follows_turkish_alphabet() -> None:
    words = ["Zebra", "Çocuk", "Cam", "İnce", "Ilık", "Dönüşüm", "1984", "Öykü", "Ok"]
    assert sorted(words, key=sort_key) == [
        "1984", "Cam", "Çocuk", "Dönüşüm", "Ilık", "İnce", "Ok", "Öykü", "Zebra",
    ]


def test_sort_key_case_insensitive_and_word_boundary() -> None:
    assert sort_key("ana fikir") < sort_key("Anadolu")
    assert sort_key("ABC") == sort_key("abc")


def test_sort_key_unknown_characters_after_letters() -> None:
    assert sort_key("z") < sort_key("Ω")


def test_clean_text_removes_control_chars_and_spaces() -> None:
    assert clean_text("  a​\u0007  b\n c ") == "a b c"
    assert clean_text("a  \n\n\n\nb", multiline=True) == "a\n\nb"


def test_strip_html() -> None:
    assert strip_html("<p>Bir &amp; iki</p><p>üç<br/>dört</p>") == "Bir & iki\nüç\ndört"


# --------------------------------------------------------------------------- ISBN


def test_isbn_parse() -> None:
    assert isbn.parse("978-0-306-40615-7") == "9780306406157"
    assert isbn.parse("0-306-40615-2") == "9780306406157"
    assert isbn.parse("0-8044-2957-x") == "9780804429573"
    assert isbn.parse("9780306406158") is None  # sağlama hatalı
    assert isbn.parse("1234") is None
    assert isbn.parse("orwell") is None


def test_isbn_validators() -> None:
    assert isbn.is_valid_isbn13("9780306406157")
    assert not isbn.is_valid_isbn13("9790306406157")
    assert isbn.is_valid_isbn10("080442957X")
    assert not isbn.is_valid_isbn10("0804429571")


@pytest.mark.parametrize(
    "html",
    ["a<br>b", "a<br/>b", "a<br />b", "a< br / >b", "a<BR\t/\t>b", "a</p>b", "a< /div >b", "a</li>b"],
)
def test_strip_html_block_breaks(html: str) -> None:
    assert strip_html(html) == "a\nb"


def test_strip_html_block_break_is_fast_on_long_input() -> None:
    # Eski desen ("\s*/?\s*") uzun boşluk dizilerinde geri izlemeyle yavaşlıyordu.
    assert strip_html("<br" + " " * 50_000 + "x") == "<br x"


def test_clean_text_removes_bidi_and_zero_width_chars() -> None:
    hidden = "\u200b\u200f\u202a\u202e\u2066\u2069"
    assert clean_text(f"a{hidden}b") == "ab"
