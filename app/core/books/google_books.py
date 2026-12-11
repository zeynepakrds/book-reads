"""Google Books API istemcisi (docs/06 Bölüm 4).

FastAPI'den bağımsızdır; yalnızca ``httpx`` kullanır. Kurallar:

1. API anahtarı yalnızca ``GOOGLE_BOOKS_API_KEY`` ortam değişkeninden gelir;
   loglara ve hata mesajlarına yazılmaz.
2. Zaman aşımı 5 sn; ağ hatasında tek yeniden deneme, 429/kota hatasında hiç.
3. Arama sonuçları aynı sorgu için 24 saat önbellekte tutulur.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core.books import isbn as isbn_lib
from app.core.books.constants import (
    AUTHOR_MAX,
    AUTHORS_MAX_COUNT,
    PAGE_COUNT_MAX,
    PAGE_COUNT_MIN,
    PUBLISHER_MAX,
    TITLE_MAX,
    UNKNOWN_AUTHOR,
    YEAR_MAX,
    YEAR_MIN,
)
from app.core.books.text import clean_text, strip_html

log = logging.getLogger(__name__)

BASE_URL = "https://www.googleapis.com/books/v1"
DEFAULT_TIMEOUT = 5.0
SEARCH_CACHE_TTL = 24 * 60 * 60
MAX_RESULTS = 40
_VOLUME_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


# --------------------------------------------------------------------------- hatalar


class GoogleBooksError(Exception):
    """Google Books kaynaklı hata (502 ``external_api_error``)."""


class GoogleBooksUnavailable(GoogleBooksError):
    """Ağ hatası, zaman aşımı veya 5xx."""


class GoogleBooksQuotaExceeded(GoogleBooksError):
    """429 veya kota/hız sınırı (503 ``external_api_quota_exceeded``)."""


class GoogleBookNotFound(GoogleBooksError):
    """Kitap Google'da yok (404 ``external_book_not_found``)."""


# --------------------------------------------------------------------------- veri


@dataclass(frozen=True)
class GoogleBook:
    """Google'dan gelen bir cildin ``books`` tablosuna eşlenmiş hali."""

    google_books_id: str
    title: str
    authors: list[str]
    subtitle: str | None = None
    publisher: str | None = None
    published_year: int | None = None
    language: str | None = None
    description: str | None = None
    page_count: int | None = None
    isbn_13: str | None = None
    isbn_10: str | None = None
    cover_url: str | None = None
    extra: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)


def _opt_str(value: Any, max_len: int) -> str | None:
    if not isinstance(value, str):
        return None
    s = clean_text(value)
    return s[:max_len] if s else None


def _year(value: Any) -> int | None:
    if not isinstance(value, str):
        return None
    m = re.match(r"^(-?\d{1,4})", value.strip())
    if not m:
        return None
    y = int(m.group(1))
    return y if YEAR_MIN <= y <= YEAR_MAX else None


def _page_count(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value if PAGE_COUNT_MIN <= value <= PAGE_COUNT_MAX else None


def _cover(image_links: Any) -> str | None:
    if not isinstance(image_links, dict):
        return None
    url = image_links.get("thumbnail") or image_links.get("smallThumbnail")
    if not isinstance(url, str) or not url:
        return None
    if url.startswith("http://"):
        url = "https://" + url[len("http://") :]
    if not url.startswith("https://"):
        return None
    url = re.sub(r"&edge=curl", "", url)
    return url


def _language(value: Any) -> str | None:
    if (
        isinstance(value, str)
        and len(value) <= 10
        and re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", value)
    ):
        return value
    return None


def map_volume(volume: dict[str, Any]) -> GoogleBook:
    """Google ``volume`` nesnesini ``GoogleBook``'a çevirir.

    Eksik/hatalı alanlar ``None`` olur; ``title`` yoksa ``ValueError``.
    """
    vid = volume.get("id")
    if not isinstance(vid, str) or not _VOLUME_ID_RE.match(vid):
        raise ValueError("Geçersiz Google Books kimliği")
    info = volume.get("volumeInfo") or {}
    if not isinstance(info, dict):
        raise ValueError("volumeInfo eksik")

    title = _opt_str(info.get("title"), TITLE_MAX)
    if not title:
        raise ValueError("Başlık eksik")

    raw_authors = info.get("authors")
    authors = []
    if isinstance(raw_authors, list):
        for a in raw_authors[:AUTHORS_MAX_COUNT]:
            s = _opt_str(a, AUTHOR_MAX)
            if s and s not in authors:
                authors.append(s)
    if not authors:
        authors = [UNKNOWN_AUTHOR]

    isbn_13 = isbn_10 = None
    for ident in info.get("industryIdentifiers") or []:
        if not isinstance(ident, dict):
            continue
        kind, value = ident.get("type"), ident.get("identifier")
        if not isinstance(value, str):
            continue
        value = isbn_lib.normalize(value)
        if kind == "ISBN_13" and isbn_lib.is_valid_isbn13(value):
            isbn_13 = value
        elif kind == "ISBN_10" and isbn_lib.is_valid_isbn10(value):
            isbn_10 = value
    if isbn_13 is None and isbn_10 is not None:
        isbn_13 = isbn_lib.isbn10_to_13(isbn_10)

    description = info.get("description")
    description = strip_html(description) or None if isinstance(description, str) else None

    return GoogleBook(
        google_books_id=vid,
        title=title,
        subtitle=_opt_str(info.get("subtitle"), TITLE_MAX),
        authors=authors,
        publisher=_opt_str(info.get("publisher"), PUBLISHER_MAX),
        published_year=_year(info.get("publishedDate")),
        language=_language(info.get("language")),
        description=description,
        page_count=_page_count(info.get("pageCount")),
        isbn_13=isbn_13,
        isbn_10=isbn_10,
        cover_url=_cover(info.get("imageLinks")),
    )


# --------------------------------------------------------------------------- önbellek


class _TTLCache:
    def __init__(self, ttl: float, max_entries: int = 1000) -> None:
        self.ttl = ttl
        self.max_entries = max_entries
        self._data: dict[tuple, tuple[float, list[GoogleBook]]] = {}
        self._lock = threading.Lock()

    def get(self, key: tuple) -> list[GoogleBook] | None:
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            expires, value = hit
            if expires < time.monotonic():
                del self._data[key]
                return None
            return value

    def set(self, key: tuple, value: list[GoogleBook]) -> None:
        with self._lock:
            if len(self._data) >= self.max_entries:
                # En eskiyi at (ekleme sırası korunur).
                self._data.pop(next(iter(self._data)))
            self._data[key] = (time.monotonic() + self.ttl, value)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


# --------------------------------------------------------------------------- istemci


class GoogleBooksClient:
    """Google Books v1 istemcisi.

    ``transport`` yalnızca testlerde verilir (``httpx.MockTransport``).
    """

    def __init__(
        self,
        api_key: str | None = None,
        *,
        timeout: float = DEFAULT_TIMEOUT,
        cache_ttl: float = SEARCH_CACHE_TTL,
        transport: httpx.BaseTransport | None = None,
        base_url: str = BASE_URL,
    ) -> None:
        self._api_key = api_key or None
        self._http = httpx.Client(
            base_url=base_url,
            timeout=timeout,
            transport=transport,
            headers={"Accept": "application/json"},
        )
        self._cache = _TTLCache(cache_ttl)

    def close(self) -> None:
        self._http.close()

    def __enter__(self) -> GoogleBooksClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- iç

    def _params(self, extra: dict[str, Any]) -> dict[str, Any]:
        params = dict(extra)
        if self._api_key:
            params["key"] = self._api_key
        return params

    def _get(self, path: str, params: dict[str, Any]) -> httpx.Response:
        last_exc: Exception | None = None
        for attempt in range(2):  # ilk deneme + ağ hatasında tek yeniden deneme
            try:
                return self._http.get(path, params=self._params(params))
            except httpx.TransportError as exc:  # zaman aşımı dahil
                last_exc = exc
                log.warning("Google Books isteği başarısız (deneme %d): %s", attempt + 1, type(exc).__name__)
        raise GoogleBooksUnavailable("Google Books'a ulaşılamadı.") from last_exc

    @staticmethod
    def _raise_for_status(resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        if resp.status_code == 429:
            raise GoogleBooksQuotaExceeded("Google Books kotası doldu.")
        if resp.status_code == 403:
            reason = ""
            try:
                errors = resp.json().get("error", {}).get("errors") or []
                reason = (errors[0] or {}).get("reason", "") if errors else ""
            except (ValueError, AttributeError, IndexError):
                pass
            if "limit" in reason.lower() or "quota" in reason.lower():
                raise GoogleBooksQuotaExceeded("Google Books kotası doldu.")
            raise GoogleBooksError("Google Books isteği reddetti.")
        if resp.status_code == 404:
            raise GoogleBookNotFound("Kitap Google Books'ta bulunamadı.")
        if resp.status_code >= 500:
            raise GoogleBooksUnavailable("Google Books geçici olarak yanıt vermiyor.")
        raise GoogleBooksError(f"Google Books beklenmeyen yanıt verdi ({resp.status_code}).")

    @staticmethod
    def _json(resp: httpx.Response) -> dict[str, Any]:
        try:
            data = resp.json()
        except ValueError as exc:
            raise GoogleBooksError("Google Books geçersiz yanıt verdi.") from exc
        if not isinstance(data, dict):
            raise GoogleBooksError("Google Books geçersiz yanıt verdi.")
        return data

    # ---- dış

    def search(self, query: str, *, limit: int = 10, lang: str | None = None) -> list[GoogleBook]:
        """Sorguyla kitap arar. Geçerli ISBN verilirse ``isbn:`` sorgusu kullanılır."""
        query = clean_text(query)
        if not query:
            return []
        limit = max(1, min(limit, MAX_RESULTS))
        parsed = isbn_lib.parse(query)
        q = f"isbn:{parsed}" if parsed else query

        key = (q.casefold(), limit, lang)
        cached = self._cache.get(key)
        if cached is not None:
            return cached

        params: dict[str, Any] = {"q": q, "maxResults": limit, "printType": "books"}
        if lang:
            params["langRestrict"] = lang
        resp = self._get("/volumes", params)
        self._raise_for_status(resp)
        data = self._json(resp)

        results: list[GoogleBook] = []
        seen: set[str] = set()
        for item in data.get("items") or []:
            if not isinstance(item, dict):
                continue
            try:
                book = map_volume(item)
            except ValueError:
                continue
            if book.google_books_id in seen:
                continue
            seen.add(book.google_books_id)
            results.append(book)
        self._cache.set(key, results)
        return results

    def get_volume(self, google_books_id: str) -> GoogleBook:
        """Tek bir cildi getirir (önbelleğe alınmaz: içe aktarma güncel veri ister)."""
        if not _VOLUME_ID_RE.match(google_books_id):
            raise GoogleBookNotFound("Geçersiz Google Books kimliği.")
        resp = self._get(f"/volumes/{google_books_id}", {})
        self._raise_for_status(resp)
        try:
            return map_volume(self._json(resp))
        except ValueError as exc:
            raise GoogleBooksError("Google Books eksik veri döndürdü.") from exc

    def find_by_isbn(self, isbn: str) -> GoogleBook:
        """ISBN ile ilk eşleşen cildi getirir; yoksa ``GoogleBookNotFound``."""
        parsed = isbn_lib.parse(isbn)
        if not parsed:
            raise GoogleBookNotFound("Geçersiz ISBN.")
        for book in self.search(parsed, limit=5):
            if book.isbn_13 == parsed:
                return book
        raise GoogleBookNotFound("Bu ISBN ile kitap bulunamadı.")
