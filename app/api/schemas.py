"""API istek/yanıt şemaları (docs/06 Bölüm 3).

Alan adları ``docs/04`` ile tutarlı olarak snake_case'tir.
Web'deki ``Book`` tipine eşleme için bkz. ``docs/08_books_backend.md``.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from app.core.books import isbn as isbn_lib
from app.core.books.constants import (
    AUTHOR_MAX,
    AUTHORS_MAX_COUNT,
    HEX_COLOR_PATTERN,
    IDEA_TEXT_MAX,
    IDEA_TITLE_MAX,
    IDEAS_MAX,
    PAGE_COUNT_MAX,
    PAGE_COUNT_MIN,
    PUBLISHER_MAX,
    SLUG_MAX,
    SLUG_PATTERN,
    SUMMARY_MAX_PARAGRAPHS,
    SUMMARY_PARAGRAPH_MAX,
    TAGLINE_MAX,
    TITLE_MAX,
    YEAR_MAX,
    YEAR_MIN,
)
from app.core.books.text import clean_text

Category = Literal["distopya", "dunya-klasikleri", "turk-edebiyati", "ilham"]
CoverPattern = Literal["grid", "dots", "circle", "sun", "arc", "diag", "stripes", "wave"]
Source = Literal["manual", "google_books"]


def _clean(v: str) -> str:
    return clean_text(v)


def _lower(v: str) -> str:
    return v.lower()


def _line(max_len: int, min_len: int = 1):
    """Tek satırlık metin: kontrol karakterleri atılır, boşluklar sadeleşir."""
    return Annotated[
        str,
        AfterValidator(_clean),
        AfterValidator(lambda v: _check_len(v, min_len, max_len)),
    ]


def _check_len(v: str, min_len: int, max_len: int) -> str:
    if len(v) < min_len:
        raise ValueError("boş olamaz" if min_len <= 1 else f"en az {min_len} karakter olmalı")
    if len(v) > max_len:
        raise ValueError(f"en fazla {max_len} karakter olabilir")
    return v


HexColor = Annotated[
    str, StringConstraints(pattern=HEX_COLOR_PATTERN), AfterValidator(_lower)
]
Slug = Annotated[str, StringConstraints(min_length=1, max_length=SLUG_MAX, pattern=SLUG_PATTERN)]
Year = Annotated[int, Field(ge=YEAR_MIN, le=YEAR_MAX)]
PageCount = Annotated[int, Field(ge=PAGE_COUNT_MIN, le=PAGE_COUNT_MAX)]
ReadMinutes = Annotated[int, Field(ge=1, le=60)]
Difficulty = Annotated[int, Field(ge=1, le=3)]
Language = Annotated[str, StringConstraints(pattern=r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$", max_length=10)]
CoverUrl = Annotated[str, StringConstraints(pattern=r"^https://\S+$", max_length=2000)]


class Idea(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: _line(IDEA_TITLE_MAX)  # type: ignore[valid-type]
    text: _line(IDEA_TEXT_MAX)  # type: ignore[valid-type]


def _authors(v: list[str]) -> list[str]:
    out: list[str] = []
    for a in v:
        s = clean_text(a)
        if not s:
            raise ValueError("yazar adı boş olamaz")
        if len(s) > AUTHOR_MAX:
            raise ValueError(f"yazar adı en fazla {AUTHOR_MAX} karakter olabilir")
        if s not in out:
            out.append(s)
    return out


def _summary(v: list[str]) -> list[str]:
    out = [clean_text(p) for p in v]
    out = [p for p in out if p]
    for p in out:
        if len(p) > SUMMARY_PARAGRAPH_MAX:
            raise ValueError(f"her paragraf en fazla {SUMMARY_PARAGRAPH_MAX} karakter olabilir")
    return out


Authors = Annotated[
    list[str], Field(min_length=1, max_length=AUTHORS_MAX_COUNT), AfterValidator(_authors)
]
Summary = Annotated[list[str], Field(max_length=SUMMARY_MAX_PARAGRAPHS), AfterValidator(_summary)]
Ideas = Annotated[list[Idea], Field(max_length=IDEAS_MAX)]


def _isbn13(v: str | None) -> str | None:
    if v is None:
        return None
    s = isbn_lib.normalize(v)
    if not isbn_lib.is_valid_isbn13(s):
        raise ValueError("geçerli bir ISBN-13 değil")
    return s


def _isbn10(v: str | None) -> str | None:
    if v is None:
        return None
    s = isbn_lib.normalize(v)
    if not isbn_lib.is_valid_isbn10(s):
        raise ValueError("geçerli bir ISBN-10 değil")
    return s


# --------------------------------------------------------------------------- yanıtlar


class BookListItem(BaseModel):
    """Liste ve raf görünümü için özet."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    authors: list[str]
    published_year: int | None
    category: Category | None
    page_count: int | None
    read_minutes: int | None
    difficulty: int | None
    cover_url: str | None
    cover_color: str | None
    cover_ink: str | None
    cover_pattern: CoverPattern | None
    tagline: str | None


class BookDetail(BookListItem):
    """Kitabın tüm alanları (``google_synced_at`` ve iç alanlar hariç)."""

    subtitle: str | None
    publisher: str | None
    language: str | None
    description: str | None
    page_count_verified: bool
    isbn_13: str | None
    isbn_10: str | None
    source: Source
    google_books_id: str | None
    summary: list[str]
    ideas: list[Idea]
    created_at: datetime
    updated_at: datetime


class BookList(BaseModel):
    items: list[BookListItem]
    total: int
    limit: int
    offset: int


class LocalSearchHit(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str
    title: str
    authors: list[str]
    page_count: int | None
    cover_url: str | None


class GoogleSearchHit(BaseModel):
    google_books_id: str
    title: str
    subtitle: str | None
    authors: list[str]
    publisher: str | None
    published_year: int | None
    page_count: int | None
    isbn_13: str | None
    cover_url: str | None
    language: str | None
    in_catalog: bool
    catalog_id: uuid.UUID | None


GoogleStatus = Literal["ok", "skipped", "unavailable", "quota_exceeded", "rate_limited"]


class SearchResponse(BaseModel):
    query: str
    local: list[LocalSearchHit]
    google: list[GoogleSearchHit]
    google_status: GoogleStatus


class ErrorInfo(BaseModel):
    code: str
    message: str
    details: list[dict] | None = None


class ErrorResponse(BaseModel):
    error: ErrorInfo
    book_id: uuid.UUID | None = None


# --------------------------------------------------------------------------- istekler


class ImportRequest(BaseModel):
    """Google Books'tan içe aktarma: ``google_books_id`` veya ``isbn``'den tam olarak biri."""

    model_config = ConfigDict(extra="forbid")

    google_books_id: Annotated[
        str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,32}$")
    ] | None = None
    isbn: str | None = None
    category: Category | None = None

    @field_validator("isbn")
    @classmethod
    def _valid_isbn(cls, v: str | None) -> str | None:
        if v is None:
            return None
        parsed = isbn_lib.parse(v)
        if not parsed:
            raise ValueError("geçerli bir ISBN-10 veya ISBN-13 değil")
        return parsed

    @model_validator(mode="after")
    def _exactly_one(self) -> ImportRequest:
        if (self.google_books_id is None) == (self.isbn is None):
            raise ValueError("google_books_id veya isbn alanlarından tam olarak biri verilmeli")
        return self


class _EditableFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subtitle: _line(TITLE_MAX) | None = None  # type: ignore[valid-type]
    publisher: _line(PUBLISHER_MAX) | None = None  # type: ignore[valid-type]
    published_year: Year | None = None
    language: Language | None = None
    description: Annotated[str, Field(max_length=20000)] | None = None
    page_count: PageCount | None = None
    isbn_13: Annotated[str | None, AfterValidator(_isbn13)] = None
    isbn_10: Annotated[str | None, AfterValidator(_isbn10)] = None
    cover_url: CoverUrl | None = None

    category: Category | None = None
    tagline: _line(TAGLINE_MAX) | None = None  # type: ignore[valid-type]
    summary: Summary = []
    ideas: Ideas = []
    read_minutes: ReadMinutes | None = None
    difficulty: Difficulty | None = None
    cover_color: HexColor | None = None
    cover_ink: HexColor | None = None
    cover_pattern: CoverPattern | None = None


class BookCreate(_EditableFields):
    """Elle kitap ekleme (``source = 'manual'``). ``slug`` verilmezse başlıktan üretilir."""

    title: _line(TITLE_MAX)  # type: ignore[valid-type]
    authors: Authors
    slug: Slug | None = None


class BookUpdate(_EditableFields):
    """Kısmi güncelleme. Yalnızca gönderilen alanlar değişir.

    ``slug``, ``id``, ``source`` ve ``google_books_id`` değiştirilemez (422).
    """

    title: _line(TITLE_MAX) | None = None  # type: ignore[valid-type]
    authors: Authors | None = None
    summary: Summary | None = None  # type: ignore[assignment]
    ideas: Ideas | None = None  # type: ignore[assignment]
    page_count_verified: bool | None = None

    @model_validator(mode="after")
    def _not_null_required(self) -> BookUpdate:
        for name in ("title", "authors", "summary", "ideas", "page_count_verified"):
            if name in self.model_fields_set and getattr(self, name) is None:
                raise ValueError(f"{name} null olamaz")
        return self
