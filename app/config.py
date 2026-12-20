"""Ortam değişkenlerinden okunan ayarlar.

Gizli değerler (API anahtarı, yönetici anahtarı, veritabanı parolası) yalnızca
ortam değişkenlerinden gelir; repoya yazılmaz. Örnek için ``.env.example``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache

DEFAULT_DATABASE_URL = "sqlite:///./bookreads-dev.db"


def _csv(value: str | None) -> list[str]:
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def _int(value: str | None, default: int) -> int:
    if value is None or not value.strip():
        return default
    try:
        return max(0, int(value))
    except ValueError as exc:
        raise ValueError(f"Tam sayı bekleniyordu: {value!r}") from exc


@dataclass(frozen=True)
class Settings:
    #: SQLAlchemy adresi. Üretim: ``postgresql+psycopg://<kullanıcı>@<sunucu>/bookreads``;
    #: parola dahil tam adres yalnızca ``DATABASE_URL`` ortam değişkeninde durur.
    database_url: str = DEFAULT_DATABASE_URL
    #: Google Books API anahtarı. Yoksa anahtarsız (ortak, düşük) kota kullanılır.
    google_books_api_key: str | None = None
    #: Google Books API kökü. Yalnızca testlerde (yerel sahte sunucu) değiştirilir.
    google_books_base_url: str = "https://www.googleapis.com/books/v1"
    #: Yönetici uçları için geçici servis anahtarı (docs/06 Açık Konu 1 kararına kadar).
    #: Tanımlı değilse yönetici uçları kapalıdır (403).
    admin_token: str | None = None
    #: Tarayıcıdan doğrudan erişecek kökenler (ör. ``http://localhost:3000``).
    cors_origins: tuple[str, ...] = ()
    #: Google araması (``source=google|all``) için istemci IP'si başına dakikalık sınır.
    #: 0 sınırı kapatır. Yönetici anahtarıyla gelen istekler sınırlanmaz.
    google_search_per_minute: int = 10
    #: Tüm istemciler için toplam dakikalık Google arama sınırı (günlük kotayı korur). 0: kapalı.
    google_search_global_per_minute: int = 60
    #: ``X-Forwarded-For`` başlığına güvenilecek vekil sunucular (ör. Next.js sunucusunun IP'si).
    trusted_proxies: tuple[str, ...] = ("127.0.0.1", "::1")
    #: ``POST /api/v1/reading-logs`` için üye başına dakikalık sınır. 0: kapalı.
    reading_logs_per_minute: int = 30

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL,
            google_books_api_key=os.environ.get("GOOGLE_BOOKS_API_KEY") or None,
            google_books_base_url=os.environ.get("GOOGLE_BOOKS_BASE_URL")
            or "https://www.googleapis.com/books/v1",
            admin_token=os.environ.get("BOOKS_ADMIN_TOKEN") or None,
            cors_origins=tuple(_csv(os.environ.get("CORS_ORIGINS"))),
            google_search_per_minute=_int(os.environ.get("GOOGLE_SEARCH_PER_MINUTE"), 10),
            google_search_global_per_minute=_int(
                os.environ.get("GOOGLE_SEARCH_GLOBAL_PER_MINUTE"), 60
            ),
            trusted_proxies=tuple(_csv(os.environ.get("TRUSTED_PROXIES")))
            or ("127.0.0.1", "::1"),
            reading_logs_per_minute=_int(os.environ.get("READING_LOGS_PER_MINUTE"), 30),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
