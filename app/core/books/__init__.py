"""Kitap kataloğu çekirdeği: slug, ISBN, Türkçe metin ve Google Books istemcisi.

Bu paket FastAPI'ye ve veritabanına bağlı değildir; tek başına test edilir.
"""

from app.core.books.google_books import (
    GoogleBook,
    GoogleBookNotFound,
    GoogleBooksClient,
    GoogleBooksError,
    GoogleBooksQuotaExceeded,
    GoogleBooksUnavailable,
    map_volume,
)
from app.core.books.slug import is_valid_slug, slugify, unique_slug

__all__ = [
    "GoogleBook",
    "GoogleBookNotFound",
    "GoogleBooksClient",
    "GoogleBooksError",
    "GoogleBooksQuotaExceeded",
    "GoogleBooksUnavailable",
    "is_valid_slug",
    "map_volume",
    "slugify",
    "unique_slug",
]
