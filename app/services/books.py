"""Kitap kataloğu iş mantığı: listeleme, arama, ekleme, içe aktarma, güncelleme.

HTTP'den bağımsızdır; hatalar ``CatalogError`` olarak yükseltilir ve API
katmanında docs/06 Bölüm 3.7'deki hata gövdesine çevrilir.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.books import isbn as isbn_lib
from app.core.books.google_books import (
    GoogleBook,
    GoogleBookNotFound,
    GoogleBooksClient,
    GoogleBooksError,
    GoogleBooksQuotaExceeded,
)
from app.core.books.slug import unique_slug
from app.core.books.text import fold, sort_key
from app.db.models import Book


@dataclass
class CatalogError(Exception):
    status: int
    code: str
    message: str
    book_id: uuid.UUID | None = None
    details: list[dict] | None = field(default=None)
    #: Yanıta eklenecek başlıklar (ör. ``Retry-After``).
    headers: dict[str, str] | None = field(default=None)

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


def not_found() -> CatalogError:
    return CatalogError(404, "book_not_found", "Kitap bulunamadı.")


def already_exists(book_id: uuid.UUID) -> CatalogError:
    return CatalogError(409, "book_already_exists", "Bu kitap zaten katalogda.", book_id=book_id)


def _google_error(exc: GoogleBooksError) -> CatalogError:
    if isinstance(exc, GoogleBookNotFound):
        return CatalogError(404, "external_book_not_found", "Kitap Google Books'ta bulunamadı.")
    if isinstance(exc, GoogleBooksQuotaExceeded):
        return CatalogError(
            503, "external_api_quota_exceeded", "Google Books kotası doldu, daha sonra tekrar dene."
        )
    return CatalogError(502, "external_api_error", "Google Books'tan yanıt alınamadı.")


# --------------------------------------------------------------------------- yardımcılar


def refresh_derived(book: Book) -> None:
    """Arama ve sıralama alanlarını yeniden hesaplar."""
    book.title_sort = sort_key(book.title)
    parts = [book.title, book.subtitle or "", *book.authors]
    book.search_text = fold(" ".join(p for p in parts if p))


def _slug_exists(session: Session):
    def exists(slug: str) -> bool:
        return session.scalar(select(Book.id).where(Book.slug == slug)) is not None

    return exists


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _commit_new(session: Session, book: Book) -> Book:
    """Yeni kitabı kaydeder; eşzamanlı çakışmayı 409'a çevirir."""
    session.add(book)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        for column, value in (
            (Book.google_books_id, book.google_books_id),
            (Book.isbn_13, book.isbn_13),
        ):
            if value is None:
                continue
            existing = session.scalar(select(Book.id).where(column == value))
            if existing is not None:
                raise already_exists(existing) from None
        if session.scalar(select(Book.id).where(Book.slug == book.slug)) is not None:
            raise CatalogError(409, "slug_taken", "Bu adres (slug) zaten kullanılıyor.") from None
        raise
    session.refresh(book)
    return book


# --------------------------------------------------------------------------- okuma


def list_books(
    session: Session, *, category: str | None, limit: int, offset: int
) -> tuple[list[Book], int]:
    stmt = select(Book)
    count = select(func.count()).select_from(Book)
    if category:
        stmt = stmt.where(Book.category == category)
        count = count.where(Book.category == category)
    total = session.scalar(count) or 0
    items = session.scalars(
        stmt.order_by(Book.title_sort, Book.id).limit(limit).offset(offset)
    ).all()
    return list(items), total


def get_book(session: Session, book_id: uuid.UUID) -> Book:
    book = session.get(Book, book_id)
    if book is None:
        raise not_found()
    return book


def get_book_by_slug(session: Session, slug: str) -> Book:
    book = session.scalar(select(Book).where(Book.slug == slug))
    if book is None:
        raise not_found()
    return book


def search_local(session: Session, query: str, *, limit: int) -> list[Book]:
    """Başlık, alt başlık ve yazarlarda; Türkçe harf ve aksan farkı gözetmeden arar."""
    parsed_isbn = isbn_lib.parse(query)
    if parsed_isbn:
        book = session.scalar(select(Book).where(Book.isbn_13 == parsed_isbn))
        if book is not None:
            return [book]
    terms = [t for t in fold(query).split(" ") if t][:8]
    if not terms:
        return []
    stmt = select(Book)
    for term in terms:
        stmt = stmt.where(Book.search_text.like(f"%{_escape_like(term)}%", escape="\\"))
    return list(session.scalars(stmt.order_by(Book.title_sort, Book.id).limit(limit)).all())


SearchSource = Literal["local", "google", "all"]


def search(
    session: Session,
    google: GoogleBooksClient | None,
    query: str,
    *,
    source: SearchSource,
    limit: int,
    google_allowed: bool = True,
) -> dict[str, Any]:
    """Yerel katalogda ve istenirse Google Books'ta arar.

    Google hatası yerel sonuçları engellemez: ``google_status`` durumu bildirir.
    ``google_allowed=False`` ise (hız sınırı) Google'a gidilmez: ``rate_limited``.
    """
    local = search_local(session, query, limit=limit) if source in ("local", "all") else []
    google_hits: list[dict[str, Any]] = []
    status = "skipped"
    if source in ("google", "all"):
        if not google_allowed:
            status = "rate_limited"
        elif google is None:
            status = "unavailable"
        else:
            try:
                results = google.search(query, limit=limit)
                status = "ok"
            except GoogleBooksQuotaExceeded:
                results, status = [], "quota_exceeded"
            except GoogleBooksError:
                results, status = [], "unavailable"
            google_hits = _mark_in_catalog(session, results)
    return {"query": query, "local": local, "google": google_hits, "google_status": status}


def _mark_in_catalog(session: Session, results: list[GoogleBook]) -> list[dict[str, Any]]:
    if not results:
        return []
    ids = [r.google_books_id for r in results]
    isbns = [r.isbn_13 for r in results if r.isbn_13]
    conds = [Book.google_books_id.in_(ids)]
    if isbns:
        conds.append(Book.isbn_13.in_(isbns))
    rows = session.execute(
        select(Book.id, Book.google_books_id, Book.isbn_13).where(or_(*conds))
    ).all()
    by_gid = {r.google_books_id: r.id for r in rows if r.google_books_id}
    by_isbn = {r.isbn_13: r.id for r in rows if r.isbn_13}
    out = []
    for r in results:
        catalog_id = by_gid.get(r.google_books_id) or (by_isbn.get(r.isbn_13) if r.isbn_13 else None)
        out.append(
            {
                "google_books_id": r.google_books_id,
                "title": r.title,
                "subtitle": r.subtitle,
                "authors": r.authors,
                "publisher": r.publisher,
                "published_year": r.published_year,
                "page_count": r.page_count,
                "isbn_13": r.isbn_13,
                "cover_url": r.cover_url,
                "language": r.language,
                "in_catalog": catalog_id is not None,
                "catalog_id": catalog_id,
            }
        )
    return out


# --------------------------------------------------------------------------- yazma


def create_book(session: Session, data: dict[str, Any]) -> Book:
    """Elle kitap ekler (``source = 'manual'``).

    ``data``: ``BookCreate.model_dump()``. Sayfa sayısı yönetici tarafından
    girildiği için ``page_count_verified = True`` olur.
    """
    data = dict(data)
    slug = data.pop("slug", None)
    book_id = uuid.uuid4()

    if data.get("isbn_13"):
        existing = session.scalar(select(Book.id).where(Book.isbn_13 == data["isbn_13"]))
        if existing is not None:
            raise already_exists(existing)

    if slug:
        if _slug_exists(session)(slug):
            raise CatalogError(409, "slug_taken", "Bu adres (slug) zaten kullanılıyor.")
    else:
        slug = unique_slug(data["title"], _slug_exists(session), fallback_id=book_id.hex)

    book = Book(
        id=book_id,
        slug=slug,
        source="manual",
        page_count_verified=data.get("page_count") is not None,
        **data,
    )
    refresh_derived(book)
    return _commit_new(session, book)


def import_book(
    session: Session,
    google: GoogleBooksClient | None,
    *,
    google_books_id: str | None = None,
    isbn: str | None = None,
    category: str | None = None,
) -> Book:
    """Google Books'taki bir kitabı kataloğa ekler (docs/06 Bölüm 3.5)."""
    if google is None:
        raise CatalogError(502, "external_api_error", "Google Books istemcisi yapılandırılmamış.")

    if google_books_id:
        existing = session.scalar(select(Book.id).where(Book.google_books_id == google_books_id))
        if existing is not None:
            raise already_exists(existing)
    if isbn:
        existing = session.scalar(select(Book.id).where(Book.isbn_13 == isbn))
        if existing is not None:
            raise already_exists(existing)

    try:
        gb = google.get_volume(google_books_id) if google_books_id else google.find_by_isbn(isbn or "")
    except GoogleBooksError as exc:
        raise _google_error(exc) from exc

    conds = [Book.google_books_id == gb.google_books_id]
    if gb.isbn_13:
        conds.append(Book.isbn_13 == gb.isbn_13)
    existing = session.scalar(select(Book.id).where(or_(*conds)))
    if existing is not None:
        raise already_exists(existing)

    book_id = uuid.uuid4()
    book = Book(
        id=book_id,
        slug=unique_slug(gb.title, _slug_exists(session), fallback_id=book_id.hex),
        title=gb.title,
        subtitle=gb.subtitle,
        authors=list(gb.authors),
        publisher=gb.publisher,
        published_year=gb.published_year,
        language=gb.language,
        description=gb.description,
        page_count=gb.page_count,
        page_count_verified=False,
        isbn_13=gb.isbn_13,
        isbn_10=gb.isbn_10,
        cover_url=gb.cover_url,
        source="google_books",
        google_books_id=gb.google_books_id,
        google_synced_at=datetime.now(timezone.utc),
        category=category,
        summary=[],
        ideas=[],
    )
    refresh_derived(book)
    return _commit_new(session, book)


def update_book(session: Session, book_id: uuid.UUID, changes: dict[str, Any]) -> Book:
    """Kısmi güncelleme. ``changes``: ``BookUpdate.model_dump(exclude_unset=True)``."""
    book = get_book(session, book_id)
    changes = dict(changes)

    new_isbn = changes.get("isbn_13")
    if new_isbn and new_isbn != book.isbn_13:
        existing = session.scalar(select(Book.id).where(Book.isbn_13 == new_isbn))
        if existing is not None and existing != book.id:
            raise CatalogError(
                409, "book_already_exists", "Bu ISBN başka bir kitapta kayıtlı.", book_id=existing
            )

    # Yönetici sayfa sayısını girdiyse doğrulanmış sayılır (aksi açıkça belirtilmedikçe).
    if "page_count" in changes and "page_count_verified" not in changes:
        changes["page_count_verified"] = changes["page_count"] is not None

    for key, value in changes.items():
        setattr(book, key, value)
    refresh_derived(book)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise CatalogError(409, "book_already_exists", "Kayıt başka bir kitapla çakışıyor.") from None
    session.refresh(book)
    return book
