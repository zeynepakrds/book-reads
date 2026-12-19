"""``/api/v1/books`` uçları (docs/06 Bölüm 3)."""

from __future__ import annotations

import uuid

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import Settings
from app.core.books.google_books import GoogleBooksClient
from app.main import create_app
from tests.test_books.helpers import FakeGoogle

BOOKS = "/api/v1/books"


def _new_book(**over) -> dict:
    body = {
        "title": "Tutunamayanlar",
        "authors": ["Oğuz Atay"],
        "published_year": 1972,
        "category": "turk-edebiyati",
        "page_count": 724,
        "read_minutes": 4,
        "difficulty": 3,
        "cover_color": "#2A6F97",
        "cover_ink": "#ffffff",
        "cover_pattern": "wave",
        "tagline": "Turgut, Selim'in izini sürerken kendini bulur.",
        "summary": ["Birinci paragraf.", "  ", "İkinci   paragraf."],
        "ideas": [{"title": "Yalnızlık", "text": "Kalabalık içinde yalnız kalmak."}],
    }
    body.update(over)
    return body


# --------------------------------------------------------------------------- listeleme


def test_list_empty(client: TestClient) -> None:
    r = client.get(BOOKS)
    assert r.status_code == 200
    assert r.json() == {"items": [], "total": 0, "limit": 20, "offset": 0}


def test_list_seeded_sorted_turkish(client: TestClient, seeded: Session) -> None:
    r = client.get(BOOKS)
    body = r.json()
    assert body["total"] == 8
    titles = [b["title"] for b in body["items"]]
    assert titles == [
        "1984", "Dönüşüm", "Hayvan Çiftliği", "Küçük Prens",
        "Kürk Mantolu Madonna", "Sefiller", "Simyacı", "Suç ve Ceza",
    ]
    item = body["items"][0]
    assert set(item) == {
        "id", "slug", "title", "authors", "published_year", "category", "page_count",
        "read_minutes", "difficulty", "cover_url", "cover_color", "cover_ink",
        "cover_pattern", "tagline",
    }
    uuid.UUID(item["id"])


def test_list_category_and_pagination(client: TestClient, seeded: Session) -> None:
    r = client.get(BOOKS, params={"category": "distopya"})
    assert {b["slug"] for b in r.json()["items"]} == {"1984", "hayvan-ciftligi"}
    assert r.json()["total"] == 2

    page = client.get(BOOKS, params={"limit": 3, "offset": 6}).json()
    assert [b["slug"] for b in page["items"]] == ["simyaci", "suc-ve-ceza"]
    assert page["total"] == 8 and page["limit"] == 3 and page["offset"] == 6


@pytest.mark.parametrize(
    "params",
    [{"category": "roman"}, {"limit": 0}, {"limit": 101}, {"offset": -1}],
)
def test_list_invalid_params(client: TestClient, params: dict) -> None:
    r = client.get(BOOKS, params=params)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert r.json()["error"]["details"]


# --------------------------------------------------------------------------- tek kitap


def test_get_by_slug_and_id(client: TestClient, seeded: Session) -> None:
    by_slug = client.get(f"{BOOKS}/by-slug/kurk-mantolu-madonna")
    assert by_slug.status_code == 200
    d = by_slug.json()
    assert d["title"] == "Kürk Mantolu Madonna"
    assert d["authors"] == ["Sabahattin Ali"]
    assert d["cover_ink"] == "#1b1a3b"
    assert d["source"] == "manual"
    assert d["page_count_verified"] is True
    assert len(d["summary"]) >= 1 and len(d["ideas"]) >= 1
    assert "google_synced_at" not in d and "search_text" not in d and "title_sort" not in d

    by_id = client.get(f"{BOOKS}/{d['id']}")
    assert by_id.status_code == 200
    assert by_id.json() == d


def test_get_not_found(client: TestClient) -> None:
    r = client.get(f"{BOOKS}/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "book_not_found", "message": "Kitap bulunamadı."}}
    assert client.get(f"{BOOKS}/by-slug/yok-boyle-kitap").status_code == 404


def test_get_invalid_id_and_slug(client: TestClient) -> None:
    assert client.get(f"{BOOKS}/12345").status_code == 422
    assert client.get(f"{BOOKS}/by-slug/Buyuk-Harf").status_code == 422


def test_unknown_route_uses_error_body(client: TestClient) -> None:
    r = client.get("/api/v1/yok")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "not_found"


# --------------------------------------------------------------------------- arama


@pytest.mark.parametrize(
    ("q", "slugs"),
    [
        ("orwell", {"1984", "hayvan-ciftligi"}),
        ("ORWELL", {"1984", "hayvan-ciftligi"}),
        ("kurk mantolu", {"kurk-mantolu-madonna"}),
        ("KÜRK", {"kurk-mantolu-madonna"}),
        ("simyacı", {"simyaci"}),
        ("SIMYACI", {"simyaci"}),
        ("exupery", {"kucuk-prens"}),
        ("ceza dostoyevski", {"suc-ve-ceza"}),
        ("100%_", set()),
    ],
)
def test_search_local(client: TestClient, seeded: Session, q: str, slugs: set) -> None:
    r = client.get(f"{BOOKS}/search", params={"q": q})
    assert r.status_code == 200
    body = r.json()
    assert {b["slug"] for b in body["local"]} == slugs
    assert body["google"] == [] and body["google_status"] == "skipped"


def test_search_local_by_isbn(client: TestClient, admin: dict) -> None:
    created = client.post(BOOKS, json=_new_book(isbn_13="978-0-306-40615-7"), headers=admin).json()
    r = client.get(f"{BOOKS}/search", params={"q": "0-306-40615-2"})
    assert [b["id"] for b in r.json()["local"]] == [created["id"]]


@pytest.mark.parametrize("q", ["a", " a ", "x" * 101])
def test_search_query_length(client: TestClient, q: str) -> None:
    r = client.get(f"{BOOKS}/search", params={"q": q})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"


def test_search_google_marks_catalog_books(
    client: TestClient, fake_google: FakeGoogle, admin: dict
) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_orwell.json")
    existing = client.post(
        BOOKS, json=_new_book(title="1984", authors=["George Orwell"], isbn_13="9780306406157"), headers=admin
    ).json()

    r = client.get(f"{BOOKS}/search", params={"q": "orwell", "source": "all"})
    body = r.json()
    assert body["google_status"] == "ok"
    assert [b["slug"] for b in body["local"]] == ["1984"]
    first, second = body["google"]
    assert first["google_books_id"] == "ORNEK1984aaA"
    assert first["in_catalog"] is True and first["catalog_id"] == existing["id"]
    assert second["in_catalog"] is False and second["catalog_id"] is None
    assert second["isbn_13"] == "9780804429573"


def test_search_google_only_skips_local(client: TestClient, seeded: Session, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_orwell.json")
    body = client.get(f"{BOOKS}/search", params={"q": "orwell", "source": "google", "limit": 5}).json()
    assert body["local"] == []
    assert len(body["google"]) == 2
    assert fake_google.requests[0].url.params["maxResults"] == "5"


@pytest.mark.parametrize(
    ("status", "fixture", "expected"),
    [(429, "error_429.json", "quota_exceeded"), (500, None, "unavailable")],
)
def test_search_google_failure_keeps_local(
    client: TestClient, seeded: Session, fake_google: FakeGoogle, status: int, fixture: str | None, expected: str
) -> None:
    fake_google.on("/books/v1/volumes", status=status, fixture=fixture, json_body={})
    r = client.get(f"{BOOKS}/search", params={"q": "orwell", "source": "all"})
    assert r.status_code == 200
    body = r.json()
    assert body["google_status"] == expected
    assert body["google"] == []
    assert len(body["local"]) == 2


# --------------------------------------------------------------------------- yönetici yetkisi


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("post", BOOKS, _new_book()),
        ("post", f"{BOOKS}/import", {"google_books_id": "ORNEK1984aaA"}),
        ("patch", f"{BOOKS}/{uuid.uuid4()}", {"tagline": "yeni"}),
    ],
)
def test_admin_endpoints_require_token(client: TestClient, method: str, path: str, body: dict) -> None:
    r = getattr(client, method)(path, json=body)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"

    r = getattr(client, method)(path, json=body, headers={"Authorization": "Bearer yanlis"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "forbidden"


def test_admin_disabled_without_configured_token(engine, google_client: GoogleBooksClient, db_url: str) -> None:
    app = create_app(Settings(database_url=db_url, admin_token=None), engine=engine, google=google_client)
    with TestClient(app) as c:
        r = c.post(BOOKS, json=_new_book(), headers={"Authorization": "Bearer herhangi"})
    assert r.status_code == 403


# --------------------------------------------------------------------------- elle ekleme


def test_create_book(client: TestClient, admin: dict) -> None:
    r = client.post(BOOKS, json=_new_book(), headers=admin)
    assert r.status_code == 201
    d = r.json()
    assert d["slug"] == "tutunamayanlar"
    assert d["source"] == "manual"
    assert d["google_books_id"] is None
    assert d["page_count_verified"] is True
    assert d["summary"] == ["Birinci paragraf.", "İkinci paragraf."]
    assert d["cover_color"] == "#2a6f97"  # küçük harfe çevrilir
    assert client.get(f"{BOOKS}/by-slug/tutunamayanlar").json()["id"] == d["id"]


def test_create_generates_unique_slug_and_detects_taken(client: TestClient, admin: dict) -> None:
    a = client.post(BOOKS, json=_new_book(title="Sefiller"), headers=admin).json()
    b = client.post(BOOKS, json=_new_book(title="Sefiller"), headers=admin).json()
    assert (a["slug"], b["slug"]) == ("sefiller", "sefiller-2")

    r = client.post(BOOKS, json=_new_book(slug="sefiller"), headers=admin)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "slug_taken"


def test_create_minimal_book(client: TestClient, admin: dict) -> None:
    r = client.post(BOOKS, json={"title": "???", "authors": ["Anonim"]}, headers=admin)
    assert r.status_code == 201
    d = r.json()
    assert d["slug"].startswith("kitap-")
    assert d["page_count"] is None and d["page_count_verified"] is False
    assert d["summary"] == [] and d["ideas"] == []


def test_create_duplicate_isbn(client: TestClient, admin: dict) -> None:
    first = client.post(BOOKS, json=_new_book(isbn_13="9780306406157"), headers=admin).json()
    r = client.post(BOOKS, json=_new_book(title="Başka", isbn_13="9780306406157"), headers=admin)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "book_already_exists"
    assert r.json()["book_id"] == first["id"]


@pytest.mark.parametrize(
    "override",
    [
        {"title": "   "},
        {"authors": []},
        {"authors": [" "]},
        {"category": "roman"},
        {"page_count": 0},
        {"page_count": 10001},
        {"difficulty": 4},
        {"read_minutes": 61},
        {"cover_color": "red"},
        {"cover_ink": "#fff"},
        {"cover_pattern": "zigzag"},
        {"cover_url": "http://example.com/a.jpg"},
        {"isbn_13": "9780306406158"},
        {"isbn_10": "123"},
        {"slug": "Buyuk Harf"},
        {"summary": ["p"] * 7},
        {"ideas": [{"title": "t", "text": "x"}] * 5},
        {"ideas": [{"title": "t" * 61, "text": "x"}]},
        {"ideas": [{"title": "t", "text": "x", "fazla": 1}]},
        {"tagline": "x" * 161},
        {"source": "google_books"},
        {"id": str(uuid.uuid4())},
    ],
)
def test_create_validation(client: TestClient, admin: dict, override: dict) -> None:
    r = client.post(BOOKS, json=_new_book(**override), headers=admin)
    assert r.status_code == 422, r.json()
    assert r.json()["error"]["code"] == "validation_error"


# --------------------------------------------------------------------------- içe aktarma


def test_import_by_google_id(client: TestClient, admin: dict, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes/ORNEK1984aaA", fixture="volume_full.json")
    r = client.post(f"{BOOKS}/import", json={"google_books_id": "ORNEK1984aaA", "category": "distopya"}, headers=admin)
    assert r.status_code == 201, r.json()
    d = r.json()
    assert d["source"] == "google_books"
    assert d["google_books_id"] == "ORNEK1984aaA"
    assert d["slug"] == "bin-dokuz-yuz-seksen-dort"
    assert d["category"] == "distopya"
    assert d["page_count"] == 352 and d["page_count_verified"] is False
    assert d["isbn_13"] == "9780306406157"
    assert d["cover_url"].startswith("https://")
    assert d["summary"] == [] and d["ideas"] == []

    again = client.post(f"{BOOKS}/import", json={"google_books_id": "ORNEK1984aaA"}, headers=admin)
    assert again.status_code == 409
    assert again.json()["book_id"] == d["id"]
    assert len(fake_google.requests) == 1  # ikinci istekte Google'a gidilmedi


def test_import_by_isbn(client: TestClient, admin: dict, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_isbn.json")
    r = client.post(f"{BOOKS}/import", json={"isbn": "0-306-40615-2"}, headers=admin)
    assert r.status_code == 201
    assert r.json()["isbn_13"] == "9780306406157"

    again = client.post(f"{BOOKS}/import", json={"isbn": "9780306406157"}, headers=admin)
    assert again.status_code == 409


def test_import_detects_existing_isbn_after_fetch(client: TestClient, admin: dict, fake_google: FakeGoogle) -> None:
    manual = client.post(BOOKS, json=_new_book(isbn_13="9780306406157"), headers=admin).json()
    fake_google.on("/books/v1/volumes/ORNEK1984aaA", fixture="volume_full.json")
    r = client.post(f"{BOOKS}/import", json={"google_books_id": "ORNEK1984aaA"}, headers=admin)
    assert r.status_code == 409
    assert r.json()["book_id"] == manual["id"]


@pytest.mark.parametrize(
    ("status", "body", "code", "http"),
    [
        (404, {"error": {}}, "external_book_not_found", 404),
        (429, {"error": {}}, "external_api_quota_exceeded", 503),
        (500, {"error": {}}, "external_api_error", 502),
    ],
)
def test_import_google_errors(
    client: TestClient, admin: dict, fake_google: FakeGoogle, status: int, body: dict, code: str, http: int
) -> None:
    fake_google.on("/books/v1/volumes/XYZ", status=status, json_body=body)
    r = client.post(f"{BOOKS}/import", json={"google_books_id": "XYZ"}, headers=admin)
    assert r.status_code == http
    assert r.json()["error"]["code"] == code


def test_import_isbn_not_found(client: TestClient, admin: dict) -> None:
    r = client.post(f"{BOOKS}/import", json={"isbn": "9780306406157"}, headers=admin)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "external_book_not_found"


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"google_books_id": "A", "isbn": "9780306406157"},
        {"isbn": "123"},
        {"google_books_id": "../x"},
        {"google_books_id": "A", "category": "roman"},
    ],
)
def test_import_validation(client: TestClient, admin: dict, body: dict) -> None:
    r = client.post(f"{BOOKS}/import", json=body, headers=admin)
    assert r.status_code == 422


def test_import_slug_collision(client: TestClient, admin: dict, fake_google: FakeGoogle) -> None:
    client.post(BOOKS, json=_new_book(title="Bin Dokuz Yüz Seksen Dört"), headers=admin)
    fake_google.on("/books/v1/volumes/ORNEK1984aaA", fixture="volume_full.json")
    r = client.post(f"{BOOKS}/import", json={"google_books_id": "ORNEK1984aaA"}, headers=admin)
    assert r.json()["slug"] == "bin-dokuz-yuz-seksen-dort-2"


# --------------------------------------------------------------------------- güncelleme


def test_patch_updates_only_given_fields(client: TestClient, admin: dict) -> None:
    d = client.post(BOOKS, json=_new_book(), headers=admin).json()
    r = client.patch(
        f"{BOOKS}/{d['id']}",
        json={"tagline": "Yeni tanıtım.", "title": "Tutunamayanlar (Yeni Baskı)", "category": None},
        headers=admin,
    )
    assert r.status_code == 200
    u = r.json()
    assert u["tagline"] == "Yeni tanıtım."
    assert u["title"] == "Tutunamayanlar (Yeni Baskı)"
    assert u["category"] is None
    assert u["slug"] == d["slug"]  # slug değişmez
    assert u["summary"] == d["summary"] and u["page_count"] == d["page_count"]
    # arama yeni başlığı bulur
    found = client.get(f"{BOOKS}/search", params={"q": "yeni baski"}).json()["local"]
    assert [b["id"] for b in found] == [d["id"]]


def test_patch_page_count_verification(client: TestClient, admin: dict, fake_google: FakeGoogle) -> None:
    fake_google.on("/books/v1/volumes/ORNEK1984aaA", fixture="volume_full.json")
    d = client.post(f"{BOOKS}/import", json={"google_books_id": "ORNEK1984aaA"}, headers=admin).json()
    assert d["page_count_verified"] is False

    u = client.patch(f"{BOOKS}/{d['id']}", json={"page_count": 350}, headers=admin).json()
    assert u["page_count"] == 350 and u["page_count_verified"] is True

    u = client.patch(f"{BOOKS}/{d['id']}", json={"page_count_verified": False}, headers=admin).json()
    assert u["page_count_verified"] is False

    u = client.patch(f"{BOOKS}/{d['id']}", json={"page_count": None}, headers=admin).json()
    assert u["page_count"] is None and u["page_count_verified"] is False


@pytest.mark.parametrize(
    "body",
    [
        {"slug": "yeni"},
        {"id": str(uuid.uuid4())},
        {"source": "google_books"},
        {"google_books_id": "X"},
        {"title": None},
        {"authors": None},
        {"summary": None},
        {"difficulty": 9},
    ],
)
def test_patch_rejects_forbidden_or_invalid(client: TestClient, admin: dict, body: dict) -> None:
    d = client.post(BOOKS, json=_new_book(), headers=admin).json()
    r = client.patch(f"{BOOKS}/{d['id']}", json=body, headers=admin)
    assert r.status_code == 422


def test_patch_not_found_and_isbn_conflict(client: TestClient, admin: dict) -> None:
    assert client.patch(f"{BOOKS}/{uuid.uuid4()}", json={"tagline": "x"}, headers=admin).status_code == 404

    a = client.post(BOOKS, json=_new_book(isbn_13="9780306406157"), headers=admin).json()
    b = client.post(BOOKS, json=_new_book(title="Başka"), headers=admin).json()
    r = client.patch(f"{BOOKS}/{b['id']}", json={"isbn_13": "9780306406157"}, headers=admin)
    assert r.status_code == 409
    assert r.json()["book_id"] == a["id"]
    # kendi ISBN'ini yeniden göndermek çakışma değildir
    assert client.patch(f"{BOOKS}/{a['id']}", json={"isbn_13": "9780306406157"}, headers=admin).status_code == 200


# --------------------------------------------------------------------------- sistem


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok" and r.json()["database"] == "ok"


def test_health_reports_database_down(google_client: GoogleBooksClient) -> None:
    from app.db.base import make_engine

    engine = make_engine("postgresql+psycopg://x:y@127.0.0.1:1/yok", connect_args={"connect_timeout": 1})
    app = create_app(Settings(database_url="unused"), engine=engine, google=google_client)
    with TestClient(app) as c:
        body = c.get("/health").json()
    assert body == {"status": "degraded", "database": "unavailable", "version": body["version"]}


def test_cors_headers_when_configured(engine, google_client: GoogleBooksClient, db_url: str) -> None:
    settings = Settings(database_url=db_url, cors_origins=("http://localhost:3000",))
    with TestClient(create_app(settings, engine=engine, google=google_client)) as c:
        r = c.get(BOOKS, headers={"Origin": "http://localhost:3000"})
    assert r.headers["access-control-allow-origin"] == "http://localhost:3000"


def test_cors_preflight_allows_every_api_method(
    engine, google_client: GoogleBooksClient, db_url: str
) -> None:
    """API'nin kullandığı her yöntem tarayıcıdan da çağrılabilmeli (ör. raflardaki PUT)."""
    origin = "http://localhost:3000"
    app = create_app(
        Settings(database_url=db_url, cors_origins=(origin,)), engine=engine, google=google_client
    )
    methods = {method.upper() for path in app.openapi()["paths"].values() for method in path}
    assert "PUT" in methods
    with TestClient(app) as c:
        rejected = {
            method
            for method in methods
            if c.options(
                BOOKS,
                headers={"Origin": origin, "Access-Control-Request-Method": method},
            ).status_code
            != 200
        }
    assert rejected == set()


def test_openapi_lists_contract_paths(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for p in [BOOKS, f"{BOOKS}/search", f"{BOOKS}/by-slug/{{slug}}", f"{BOOKS}/import", f"{BOOKS}/{{book_id}}"]:
        assert p in paths


def test_unexpected_error_returns_500_body(engine, db_url: str) -> None:
    class Broken(GoogleBooksClient):
        def search(self, *a, **k):  # type: ignore[override]
            raise RuntimeError("beklenmeyen")

    broken = Broken(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    app = create_app(Settings(database_url=db_url), engine=engine, google=broken)
    with TestClient(app, raise_server_exceptions=False) as c:
        r = c.get(f"{BOOKS}/search", params={"q": "orwell", "source": "google"})
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "internal_error"
    assert "beklenmeyen" not in r.text
