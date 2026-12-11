"""Google araması hız sınırı: sınırlayıcı, istemci IP çözümü, arama ucu ve ayarlar."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from app.config import Settings
from app.core.books.google_books import GoogleBooksClient
from app.core.rate_limit import SlidingWindowLimiter, client_ip, parse_networks
from app.main import create_app
from tests.test_books.conftest import ADMIN_TOKEN
from tests.test_books.helpers import FakeGoogle

SEARCH = "/api/v1/books/search"

# --------------------------------------------------------------------------- sınırlayıcı


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_limiter_allows_up_to_limit_then_blocks() -> None:
    clock = Clock()
    lim = SlidingWindowLimiter(3, 60, clock=clock)
    assert [lim.hit("a") for _ in range(4)] == [True, True, True, False]
    assert lim.hit("b")  # anahtarlar ayrı
    assert lim.retry_after("a") == 60
    assert lim.retry_after("b") == 0


def test_limiter_window_slides() -> None:
    clock = Clock()
    lim = SlidingWindowLimiter(2, 60, clock=clock)
    lim.hit("a")
    clock.now += 30
    lim.hit("a")
    assert not lim.hit("a")
    assert lim.retry_after("a") == 30
    clock.now += 30.5  # ilk istek pencereden çıktı
    assert lim.hit("a")
    assert not lim.hit("a")


def test_limiter_disabled() -> None:
    lim = SlidingWindowLimiter(0)
    assert not lim.enabled
    assert all(lim.hit("a") for _ in range(100))


def test_limiter_bounds_memory() -> None:
    clock = Clock()
    lim = SlidingWindowLimiter(1, 60, clock=clock, max_keys=3)
    for k in "abc":
        lim.hit(k)
    clock.now += 61  # hepsi süresi dolmuş: temizlenir
    lim.hit("d")
    assert len(lim._hits) == 1
    for k in "efg":
        lim.hit(k)  # dolu ve süresi dolmamış: en eski atılır
    assert len(lim._hits) == 3


# --------------------------------------------------------------------------- istemci IP


TRUSTED = parse_networks(["127.0.0.1", "10.0.0.0/8", "::1"])


@pytest.mark.parametrize(
    ("peer", "xff", "expected"),
    [
        ("203.0.113.5", None, "203.0.113.5"),
        ("203.0.113.5", "1.2.3.4", "203.0.113.5"),  # güvenilmeyen kaynak: başlık yok sayılır
        ("127.0.0.1", "198.51.100.7", "198.51.100.7"),
        ("127.0.0.1", "6.6.6.6, 198.51.100.7, 10.0.0.2", "198.51.100.7"),  # sahte sol uç atlanır
        ("127.0.0.1", "10.0.0.3, 10.0.0.2", "10.0.0.3"),  # hepsi güvenilir
        ("127.0.0.1", "bozuk-adres", "127.0.0.1"),
        ("127.0.0.1", " , ", "127.0.0.1"),
        ("::1", "2001:db8::1", "2001:db8::1"),
        (None, None, "bilinmiyor"),
        ("testclient", "1.2.3.4", "testclient"),
    ],
)
def test_client_ip(peer: str | None, xff: str | None, expected: str) -> None:
    assert client_ip(peer, xff, TRUSTED) == expected


def test_parse_networks_rejects_garbage() -> None:
    assert parse_networks(["", " 192.168.1.0/24 "])[0].num_addresses == 256
    with pytest.raises(ValueError):
        parse_networks(["yanlis"])


# --------------------------------------------------------------------------- arama ucu


@pytest.fixture
def limited(
    engine: Engine, google_client: GoogleBooksClient, fake_google: FakeGoogle, db_url: str
) -> Iterator[TestClient]:
    fake_google.on("/books/v1/volumes", fixture="search_orwell.json")
    settings = Settings(
        database_url=db_url,
        admin_token=ADMIN_TOKEN,
        google_search_per_minute=2,
        google_search_global_per_minute=5,
        trusted_proxies=("127.0.0.1",),
    )
    with TestClient(create_app(settings, engine=engine, google=google_client)) as c:
        yield c


def _search(c: TestClient, q: str = "orwell", source: str = "google", **headers) -> dict:
    r = c.get(SEARCH, params={"q": q, "source": source}, headers=headers)
    assert r.status_code == 200
    return {"status": r.json()["google_status"], "retry": r.headers.get("retry-after"), "body": r.json()}


def test_search_rate_limited_per_client(limited: TestClient, seeded) -> None:
    assert _search(limited)["status"] == "ok"
    assert _search(limited, q="kafka")["status"] == "ok"
    third = _search(limited, q="hugo", source="all")
    assert third["status"] == "rate_limited"
    assert int(third["retry"]) >= 1
    assert third["body"]["google"] == []
    # yerel sonuçlar sınırdan etkilenmez
    assert [b["slug"] for b in _search(limited, q="hugo", source="all")["body"]["local"]] == ["sefiller"]


def test_local_search_not_counted(limited: TestClient) -> None:
    for _ in range(5):
        assert _search(limited, source="local")["status"] == "skipped"
    assert _search(limited)["status"] == "ok"


def test_admin_requests_are_not_limited(limited: TestClient) -> None:
    auth = {"Authorization": f"Bearer {ADMIN_TOKEN}"}
    for _ in range(4):
        assert _search(limited, **auth)["status"] == "ok"
    wrong = {"Authorization": "Bearer yanlis"}
    statuses = [_search(limited, **wrong)["status"] for _ in range(3)]
    assert statuses == ["ok", "ok", "rate_limited"]


def test_spoofed_forwarded_for_is_ignored(limited: TestClient) -> None:
    """TestClient'in adresi güvenilir değil: sahte başlık yeni bir kota açmaz."""
    statuses = [
        _search(limited, **{"X-Forwarded-For": f"198.51.100.{i}"})["status"] for i in range(3)
    ]
    assert statuses == ["ok", "ok", "rate_limited"]


def test_trusted_proxy_forwarded_clients_and_global_limit(
    engine: Engine, google_client: GoogleBooksClient, fake_google: FakeGoogle, db_url: str
) -> None:
    fake_google.on("/books/v1/volumes", fixture="search_orwell.json")
    settings = Settings(
        database_url=db_url,
        google_search_per_minute=2,
        google_search_global_per_minute=5,
        trusted_proxies=("testclient",),  # geçersiz ağ adı: parse_networks hata verir
    )
    with pytest.raises(ValueError):
        create_app(settings, engine=engine, google=google_client)

    app = create_app(
        Settings(database_url=db_url, google_search_per_minute=2, google_search_global_per_minute=5),
        engine=engine,
        google=google_client,
    )
    # TestClient'i güvenilir vekil gibi göstermek için ağ listesini değiştir
    app.state.trusted_networks = parse_networks(["0.0.0.0/0", "::/0"])
    with TestClient(app, client=("127.0.0.1", 50000)) as c:
        a = [_search(c, **{"X-Forwarded-For": "198.51.100.1"})["status"] for _ in range(3)]
        b = [_search(c, **{"X-Forwarded-For": "198.51.100.2"})["status"] for _ in range(3)]
        cc = [_search(c, **{"X-Forwarded-For": "198.51.100.3"})["status"] for _ in range(2)]
    assert a == ["ok", "ok", "rate_limited"]
    assert b == ["ok", "ok", "rate_limited"]
    # İstemci başına sınıra takılanlar toplama sayılmaz: 4 + 1 = 5, sonra toplam sınır doldu
    assert cc == ["ok", "rate_limited"]


# --------------------------------------------------------------------------- ayarlar


def test_settings_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GOOGLE_SEARCH_PER_MINUTE", "25")
    monkeypatch.setenv("GOOGLE_SEARCH_GLOBAL_PER_MINUTE", "0")
    monkeypatch.setenv("TRUSTED_PROXIES", "10.0.0.5, 10.1.0.0/16")
    s = Settings.from_env()
    assert (s.google_search_per_minute, s.google_search_global_per_minute) == (25, 0)
    assert s.trusted_proxies == ("10.0.0.5", "10.1.0.0/16")

    for name in ("GOOGLE_SEARCH_PER_MINUTE", "GOOGLE_SEARCH_GLOBAL_PER_MINUTE", "TRUSTED_PROXIES"):
        monkeypatch.delenv(name)
    s = Settings.from_env()
    assert (s.google_search_per_minute, s.google_search_global_per_minute) == (10, 60)
    assert s.trusted_proxies == ("127.0.0.1", "::1")

    monkeypatch.setenv("GOOGLE_SEARCH_PER_MINUTE", "-5")
    assert Settings.from_env().google_search_per_minute == 0
    monkeypatch.setenv("GOOGLE_SEARCH_PER_MINUTE", "on")
    with pytest.raises(ValueError):
        Settings.from_env()
