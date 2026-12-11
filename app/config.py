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


@dataclass(frozen=True)
class Settings:
    #: SQLAlchemy adresi. Üretim: ``postgresql+psycopg://kullanici:parola@sunucu/bookreads``
    database_url: str = DEFAULT_DATABASE_URL
    #: Google Books API anahtarı. Yoksa anahtarsız (ortak, düşük) kota kullanılır.
    google_books_api_key: str | None = None
    #: Yönetici uçları için geçici servis anahtarı (docs/06 Açık Konu 1 kararına kadar).
    #: Tanımlı değilse yönetici uçları kapalıdır (403).
    admin_token: str | None = None
    #: Tarayıcıdan doğrudan erişecek kökenler (ör. ``http://localhost:3000``).
    cors_origins: tuple[str, ...] = ()

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            database_url=os.environ.get("DATABASE_URL") or DEFAULT_DATABASE_URL,
            google_books_api_key=os.environ.get("GOOGLE_BOOKS_API_KEY") or None,
            admin_token=os.environ.get("BOOKS_ADMIN_TOKEN") or None,
            cors_origins=tuple(_csv(os.environ.get("CORS_ORIGINS"))),
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings.from_env()
