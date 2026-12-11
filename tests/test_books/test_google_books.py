"""Google Books istemcisi: alan eşlemesi, hata türleri, yeniden deneme, önbellek."""

from __future__ import annotations

import httpx
import pytest

from app.core.books.google_books import (
    GoogleBookNotFound,
    GoogleBooksClient,
    GoogleBooksError,
    GoogleBooksQuotaExceeded,
    GoogleBooksUnavailable,
    map_volume,
)
from tests.test_books.helpers import FakeGoogle, load_fixture

# --------------------------------------------------------------------------- eşleme


def test_map_full_volume() -> None:
    b = map_volume(load_fixture("volume_full.json"))
    assert b.google_books_id == "ORNEK1984aaA"
    assert b.title == "Bin Dokuz Yüz Seksen Dört"
    assert b.subtitle == "Bir Distopya"
    assert b.authors == ["George Orwell"]  # tekrar atıldı
    assert b.publisher == "Örnek Yayınevi"
    assert b.published_year == 2013
    assert b.language == "tr"
    assert b.description == "Okyanusya'da Parti her şeyi izler.\nİkinci paragraf."
    assert b.page_count == 352
    assert b.isbn_13 == "9780306406157"
    assert b.isbn_10 == "0306406152"
    assert b.cover_url is not None
    assert b.cover_url.startswith("https://books.google.com/")
    assert "edge=curl" not in b.cover_url


def test_map_sparse_volume_defaults() -> None:
    b = map_volume(load_fixture("volume_sparse.json"))
    assert b.title == "Adı Konmamış Kitap"
    assert b.authors == ["Bilinmeyen yazar"]
    assert b.page_count is None  # 0 → NULL
    assert b.isbn_13 is None  # sağlama hatalı
    assert b.published_year is None  # "c. 1900"
    assert b.language is None
    assert b.cover_url is None  # https değil
    assert b.description is None


def test_map_isbn10_only_derives_isbn13() -> None:
    item = load_fixture("search_orwell.json")["items"][1]
    b = map_volume(item)
    assert b.isbn_10 == "080442957X"
    assert b.isbn_13 == "9780804429573"
    assert b.page_count is None  # 12000 > 10000


@pytest.mark.parametrize(
    "volume",
    [
        {"id": "x", "volumeInfo": {}},
        {"id": "x", "volumeInfo": {"title": "   "}},
        {"id": "bad id!", "volumeInfo": {"title": "t"}},
        {"volumeInfo": {"title": "t"}},
        {"id": "x", "volumeInfo": "nope"},
    ],
)
def test_map_rejects_invalid(volume: dict) -> None:
    with pytest.raises(ValueError):
        map_volume(volume)


def test_map_year_variants() -> None:
    def year(value):
        return map_volume({"id": "x", "volumeInfo": {"title": "t", "publishedDate": value}}).published_year

    assert year("1949") == 1949
    assert year("1949-06") == 1949
    assert year("-400") == -400
    assert year("3000") is None
    assert year(1949) is None


# --------------------------------------------------------------------------- arama


def test_search_maps_skips_invalid_and_dedupes(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_orwell.json")
    results = google_client.search("orwell", limit=10)
    assert [r.google_books_id for r in results] == ["ORNEK1984aaA", "ORNEKanimal1"]

    req = fake_google.requests[0]
    assert req.url.params["q"] == "orwell"
    assert req.url.params["maxResults"] == "10"
    assert req.url.params["printType"] == "books"
    assert req.url.params["key"] == "secret-test-key"


def test_search_uses_isbn_query(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_isbn.json")
    google_client.search("0-306-40615-2")
    assert fake_google.requests[0].url.params["q"] == "isbn:9780306406157"


def test_search_limit_clamped_and_lang(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    google_client.search("x y", limit=500, lang="tr")
    params = fake_google.requests[0].url.params
    assert params["maxResults"] == "40"
    assert params["langRestrict"] == "tr"


def test_search_empty_query_makes_no_request(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    assert google_client.search("   ") == []
    assert fake_google.requests == []


def test_search_is_cached(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_orwell.json")
    first = google_client.search("Orwell")
    second = google_client.search("orwell")  # büyük/küçük harf aynı anahtar
    assert first == second
    assert len(fake_google.requests) == 1


def test_cache_expires() -> None:
    fake = FakeGoogle().on("/books/v1/volumes", fixture="search_orwell.json")
    with GoogleBooksClient(transport=httpx.MockTransport(fake), cache_ttl=-1) as client:
        client.search("orwell")
        client.search("orwell")
    assert len(fake.requests) == 2
    assert "key" not in fake.requests[0].url.params  # anahtarsız kullanım


def test_cache_evicts_oldest_when_full() -> None:
    fake = FakeGoogle()
    with GoogleBooksClient(transport=httpx.MockTransport(fake)) as client:
        client._cache.max_entries = 2
        for q in ("aa", "bb", "cc", "aa"):
            client.search(q)
    assert len(fake.requests) == 4  # "aa" atılmıştı


# --------------------------------------------------------------------------- hatalar


@pytest.mark.parametrize(
    ("status", "fixture", "exc"),
    [
        (429, "error_429.json", GoogleBooksQuotaExceeded),
        (403, "error_403_daily_limit.json", GoogleBooksQuotaExceeded),
        (500, None, GoogleBooksUnavailable),
        (503, None, GoogleBooksUnavailable),
        (400, None, GoogleBooksError),
    ],
)
def test_search_errors(
    google_client: GoogleBooksClient, fake_google: FakeGoogle, status: int, fixture: str | None, exc: type
) -> None:
    fake_google.on("/books/v1/volumes", status=status, fixture=fixture, json_body={"error": {}})
    with pytest.raises(exc) as info:
        google_client.search("orwell")
    assert "secret-test-key" not in str(info.value)
    assert len(fake_google.requests) == 1  # 4xx/5xx'te yeniden deneme yok


def test_403_without_quota_reason_is_generic_error(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", status=403, json_body={"error": {"errors": [{"reason": "forbidden"}]}})
    with pytest.raises(GoogleBooksError) as info:
        google_client.search("orwell")
    assert not isinstance(info.value, GoogleBooksQuotaExceeded)


def test_403_with_unparseable_body(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on_call("/books/v1/volumes", lambda r: httpx.Response(403, text="<html>"))
    with pytest.raises(GoogleBooksError):
        google_client.search("orwell")


def test_network_error_retried_once(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    calls = {"n": 0}

    def flaky(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectTimeout("zaman aşımı", request=request)
        return httpx.Response(200, json=load_fixture("search_orwell.json"))

    fake_google.on_call("/books/v1/volumes", flaky)
    assert len(google_client.search("orwell")) == 2
    assert calls["n"] == 2


def test_network_error_twice_raises_unavailable(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("bağlantı yok", request=request)

    fake_google.on_call("/books/v1/volumes", down)
    with pytest.raises(GoogleBooksUnavailable) as info:
        google_client.search("orwell")
    assert "secret-test-key" not in str(info.value)
    assert len(fake_google.requests) == 2


def test_invalid_json_body(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on_call("/books/v1/volumes", lambda r: httpx.Response(200, text="not json"))
    with pytest.raises(GoogleBooksError):
        google_client.search("orwell")
    fake_google.on_call("/books/v1/volumes", lambda r: httpx.Response(200, json=[1, 2]))
    with pytest.raises(GoogleBooksError):
        google_client.search("other")


# --------------------------------------------------------------------------- tek cilt / ISBN


def test_get_volume(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes/ORNEK1984aaA", fixture="volume_full.json")
    assert google_client.get_volume("ORNEK1984aaA").title == "Bin Dokuz Yüz Seksen Dört"


def test_get_volume_not_found(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes/YOK", status=404, json_body={"error": {"code": 404}})
    with pytest.raises(GoogleBookNotFound):
        google_client.get_volume("YOK")


def test_get_volume_invalid_id_makes_no_request(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    with pytest.raises(GoogleBookNotFound):
        google_client.get_volume("../etc")
    assert fake_google.requests == []


def test_get_volume_incomplete_data(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes/BOS", json_body={"id": "BOS", "volumeInfo": {}})
    with pytest.raises(GoogleBooksError):
        google_client.get_volume("BOS")


def test_find_by_isbn(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_isbn.json")
    assert google_client.find_by_isbn("9780306406157").google_books_id == "ORNEK1984aaA"


def test_find_by_isbn_no_exact_match(google_client: GoogleBooksClient, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_isbn.json")
    with pytest.raises(GoogleBookNotFound):
        google_client.find_by_isbn("0-8044-2957-X")
    with pytest.raises(GoogleBookNotFound):
        google_client.find_by_isbn("kitap")
