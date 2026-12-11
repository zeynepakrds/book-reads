"""Katalogdaki kitapları Google Books kayıtlarıyla eşleştirme (docs/06 Bölüm 7).

Kurallar:
- Yalnızca eksik bağlantı alanları doldurulur: ``google_books_id``, ``isbn_13``,
  ``isbn_10``, ``cover_url`` ve (boşsa) ``page_count``. Başlık, özet, ana fikirler,
  kategori ve kapak tasarımı gibi içerik alanlarına DOKUNULMAZ.
- ``source`` değişmez: elle eklenen kitap ``manual`` kalır (göç 0002).
- Yalnızca "kesin" eşleşmeler otomatik yazılır; "belirsiz" olanlar yöneticinin
  onayıyla (``approvals``) yazılır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.books.google_books import (
    GoogleBook,
    GoogleBookNotFound,
    GoogleBooksClient,
    GoogleBooksError,
    GoogleBooksQuotaExceeded,
)
from app.core.books.text import fold
from app.db.models import Book

#: Bu puan ve üstü, ISBN'li bir aday için "kesin" eşleşmedir
#: (birebir başlık 50 + yazar 30 + ISBN 10 = 90).
MATCH_THRESHOLD = 85
#: Bu puanın altındaki adaylar rapora alınmaz.
CANDIDATE_THRESHOLD = 40

Status = Literal["matched", "ambiguous", "not_found", "already_linked", "error"]


@dataclass
class Candidate:
    google: GoogleBook
    score: int
    reasons: list[str] = field(default_factory=list)
    #: Aday başka bir katalog kitabında kullanılıyorsa o kitabın slug'ı
    taken_by: str | None = None


@dataclass
class MatchResult:
    slug: str
    title: str
    authors: list[str]
    status: Status
    candidates: list[Candidate] = field(default_factory=list)
    error: str | None = None
    applied: list[str] = field(default_factory=list)

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None


# --------------------------------------------------------------------------- puanlama


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^0-9a-z]+", fold(text)) if w]


def _surname(author: str) -> str:
    words = _words(author)
    return words[-1] if words else ""


def score_candidate(book: Book, google: GoogleBook) -> Candidate:
    """Bir Google adayının katalog kitabına ne kadar uyduğunu puanlar (0-98)."""
    score = 0
    reasons: list[str] = []

    want, got = _words(book.title), _words(google.title)
    if want == got:
        score += 50
        reasons.append("başlık aynı")
    elif want and got and (" ".join(want) in " ".join(got) or " ".join(got) in " ".join(want)):
        score += 30
        reasons.append("başlık içeriyor")
    else:
        a, b = set(want), set(got)
        if a and b and len(a & b) / len(a | b) >= 0.5:
            score += 15
            reasons.append("başlık benzer")

    google_words = {w for author in google.authors for w in _words(author)}
    surnames = {_surname(a) for a in book.authors} - {""}
    if surnames and surnames & google_words:
        score += 30
        reasons.append("yazar aynı")

    if google.isbn_13:
        score += 10
        reasons.append("ISBN var")
    if google.language == "tr":
        score += 5
        reasons.append("Türkçe baskı")
    if google.page_count:
        score += 3
    return Candidate(google=google, score=score, reasons=reasons)


def _query(book: Book) -> str:
    title = book.title.replace('"', " ").strip()
    surname = _surname(book.authors[0]) if book.authors else ""
    return f'intitle:"{title}" inauthor:{surname}' if surname else f'intitle:"{title}"'


# --------------------------------------------------------------------------- arama


def _taken(session: Session, book: Book, candidates: list[Candidate]) -> None:
    """Başka bir kitapta kullanılan Google kimliği/ISBN'i işaretler."""
    ids = [c.google.google_books_id for c in candidates]
    isbns = [c.google.isbn_13 for c in candidates if c.google.isbn_13]
    conds = [Book.google_books_id.in_(ids)]
    if isbns:
        conds.append(Book.isbn_13.in_(isbns))
    rows = session.execute(
        select(Book.slug, Book.google_books_id, Book.isbn_13)
        .where(or_(*conds))
        .where(Book.id != book.id)
    ).all()
    by_gid = {r.google_books_id: r.slug for r in rows if r.google_books_id}
    by_isbn = {r.isbn_13: r.slug for r in rows if r.isbn_13}
    for c in candidates:
        c.taken_by = by_gid.get(c.google.google_books_id) or (
            by_isbn.get(c.google.isbn_13) if c.google.isbn_13 else None
        )


def match_book(
    session: Session, google: GoogleBooksClient, book: Book, *, limit: int = 10
) -> MatchResult:
    """Tek bir kitap için Google'da aday arar ve sınıflandırır."""
    result = MatchResult(slug=book.slug, title=book.title, authors=list(book.authors), status="not_found")
    if book.google_books_id:
        result.status = "already_linked"
        return result
    try:
        found = google.search(_query(book), limit=limit)
        if not found:  # tırnaklı sorgu bazen hiç sonuç vermez
            found = google.search(f"{book.title} {' '.join(book.authors)}", limit=limit)
    except GoogleBooksQuotaExceeded:
        result.status, result.error = "error", "Google Books kotası doldu."
        return result
    except GoogleBooksError as exc:
        result.status, result.error = "error", str(exc)
        return result

    # Google'ın sıralaması eşit puanlarda korunur (sorted kararlıdır).
    scored = [score_candidate(book, g) for g in found]
    candidates = sorted(
        (c for c in scored if c.score >= CANDIDATE_THRESHOLD), key=lambda c: -c.score
    )
    if candidates:
        _taken(session, book, candidates)
        candidates = [c for c in candidates if c.taken_by is None] + [
            c for c in candidates if c.taken_by is not None
        ]
    result.candidates = candidates[:5]

    best = result.best
    if best is None:
        result.status = "not_found"
    elif best.taken_by is None and best.google.isbn_13 and best.score >= MATCH_THRESHOLD:
        result.status = "matched"
    else:
        result.status = "ambiguous"
    return result


def match_catalog(
    session: Session,
    google: GoogleBooksClient,
    *,
    slugs: list[str] | None = None,
    include_linked: bool = False,
) -> list[MatchResult]:
    """Katalogdaki kitapları (veya ``slugs``) eşleştirir. Kota dolunca durur."""
    stmt = select(Book).order_by(Book.title_sort, Book.id)
    if slugs:
        stmt = stmt.where(Book.slug.in_(slugs))
    results: list[MatchResult] = []
    for book in session.scalars(stmt).all():
        if book.google_books_id and not include_linked:
            results.append(
                MatchResult(book.slug, book.title, list(book.authors), "already_linked")
            )
            continue
        r = match_book(session, google, book)
        results.append(r)
        if r.status == "error" and r.error and "kota" in r.error:
            break
    return results


# --------------------------------------------------------------------------- yazma


def link_google(session: Session, book: Book, g: GoogleBook) -> list[str]:
    """Eksik bağlantı alanlarını Google kaydından doldurur; değişen alanları döner.

    İçerik alanlarına dokunmaz. Başka kitapta kullanılan kimlik/ISBN yazılmaz.
    """
    changed: list[str] = []

    def free(column, value) -> bool:
        return session.scalar(select(Book.id).where(column == value).where(Book.id != book.id)) is None

    if book.google_books_id is None and free(Book.google_books_id, g.google_books_id):
        book.google_books_id = g.google_books_id
        changed.append("google_books_id")
    if book.isbn_13 is None and g.isbn_13 and free(Book.isbn_13, g.isbn_13):
        book.isbn_13 = g.isbn_13
        changed.append("isbn_13")
    if book.isbn_10 is None and g.isbn_10:
        book.isbn_10 = g.isbn_10
        changed.append("isbn_10")
    if book.cover_url is None and g.cover_url:
        book.cover_url = g.cover_url
        changed.append("cover_url")
    if book.page_count is None and g.page_count:
        book.page_count = g.page_count
        book.page_count_verified = False
        changed.append("page_count")
    if changed:
        book.google_synced_at = datetime.now(timezone.utc)
    return changed


def apply_matches(
    session: Session,
    google: GoogleBooksClient,
    results: list[MatchResult],
    *,
    approvals: dict[str, str] | None = None,
) -> list[MatchResult]:
    """Kesin eşleşmeleri ve onaylananları (``{slug: google_books_id}``) yazar.

    Onaylanan kimlik adaylar arasında yoksa Google'dan ayrıca getirilir.
    """
    approvals = dict(approvals or {})
    for r in results:
        chosen: GoogleBook | None = None
        if r.slug in approvals:
            gid = approvals.pop(r.slug)
            chosen = next(
                (c.google for c in r.candidates if c.google.google_books_id == gid), None
            )
            if chosen is None:
                try:
                    chosen = google.get_volume(gid)
                except GoogleBookNotFound:
                    r.error = f"Onaylanan Google kimliği bulunamadı: {gid}"
                    continue
                except GoogleBooksError as exc:
                    r.error = str(exc)
                    continue
        elif r.status == "matched" and r.best is not None:
            chosen = r.best.google
        if chosen is None:
            continue
        book = session.scalar(select(Book).where(Book.slug == r.slug))
        if book is None:  # pragma: no cover - eşleştirme ile yazma arasında silinmiş
            continue
        r.applied = link_google(session, book, chosen)
    session.commit()
    for slug in approvals:  # katalogda/sonuçlarda olmayan slug
        results.append(MatchResult(slug, "", [], "error", error="Bu slug ile kitap yok."))
    return results
