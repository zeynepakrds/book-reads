"""``/api/v1/books`` uçları (docs/06 Bölüm 3).

Sabit yollar (``/search``, ``/by-slug``, ``/import``) ``/{book_id}``'den önce
tanımlanır; aksi halde ``search`` bir kimlik sanılırdı.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Path, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import (
    BearerDep,
    get_google,
    get_session,
    google_search_gate,
    require_admin,
)
from app.api.schemas import (
    BookCreate,
    BookDetail,
    BookList,
    BookListItem,
    BookUpdate,
    Category,
    ErrorResponse,
    ImportRequest,
    SearchResponse,
)
from app.core.books.constants import SLUG_PATTERN
from app.core.books.google_books import GoogleBooksClient
from app.core.books.text import clean_text
from app.services import books as svc

router = APIRouter(prefix="/api/v1/books", tags=["books"])

SessionDep = Annotated[Session, Depends(get_session)]
GoogleDep = Annotated[GoogleBooksClient | None, Depends(get_google)]

_E = {"model": ErrorResponse}
_ADMIN_ERRORS = {401: _E, 403: _E, 422: _E}


@router.get("", response_model=BookList, summary="Kitapları listele")
def list_books(
    session: SessionDep,
    category: Category | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> BookList:
    items, total = svc.list_books(session, category=category, limit=limit, offset=offset)
    return BookList(
        items=[BookListItem.model_validate(b) for b in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/search",
    response_model=SearchResponse,
    summary="Katalogda ve Google Books'ta ara",
    responses={422: _E},
)
def search_books(
    request: Request,
    response: Response,
    credentials: BearerDep,
    session: SessionDep,
    google: GoogleDep,
    q: Annotated[str, Query(min_length=1, max_length=200)],
    source: Literal["local", "google", "all"] = "local",
    limit: Annotated[int, Query(ge=1, le=40)] = 10,
) -> dict:
    """Google sonuçları istemci başına hız sınırlıdır; sınır aşılınca yerel sonuçlar
    yine döner ve ``google_status = "rate_limited"`` olur (``Retry-After`` başlığıyla).
    """
    query = clean_text(q)
    if not 2 <= len(query) <= 100:
        raise svc.CatalogError(
            422,
            "validation_error",
            "Arama metni 2-100 karakter olmalı.",
            details=[{"loc": ["query", "q"], "msg": "2-100 karakter olmalı", "type": "string_length"}],
        )
    allowed = True
    if source != "local":
        allowed, wait = google_search_gate(request, credentials)
        if not allowed:
            response.headers["Retry-After"] = str(wait)
    return svc.search(session, google, query, source=source, limit=limit, google_allowed=allowed)


@router.get(
    "/by-slug/{slug}",
    response_model=BookDetail,
    summary="Slug ile kitap getir",
    responses={404: _E},
)
def get_book_by_slug(
    session: SessionDep,
    slug: Annotated[str, Path(max_length=80, pattern=SLUG_PATTERN)],
):
    return svc.get_book_by_slug(session, slug)


@router.post(
    "/import",
    response_model=BookDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Google Books'tan içe aktar (yönetici)",
    dependencies=[Depends(require_admin)],
    responses={**_ADMIN_ERRORS, 404: _E, 409: _E, 502: _E, 503: _E},
)
def import_book(body: ImportRequest, session: SessionDep, google: GoogleDep):
    return svc.import_book(
        session,
        google,
        google_books_id=body.google_books_id,
        isbn=body.isbn,
        category=body.category,
    )


@router.post(
    "",
    response_model=BookDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Elle kitap ekle (yönetici)",
    dependencies=[Depends(require_admin)],
    responses={**_ADMIN_ERRORS, 409: _E},
)
def create_book(body: BookCreate, session: SessionDep):
    return svc.create_book(session, body.model_dump())


@router.get(
    "/{book_id}",
    response_model=BookDetail,
    summary="Kimlikle kitap getir",
    responses={404: _E, 422: _E},
)
def get_book(session: SessionDep, book_id: uuid.UUID):
    return svc.get_book(session, book_id)


@router.patch(
    "/{book_id}",
    response_model=BookDetail,
    summary="Kitabı güncelle (yönetici)",
    dependencies=[Depends(require_admin)],
    responses={**_ADMIN_ERRORS, 404: _E, 409: _E},
)
def update_book(book_id: uuid.UUID, body: BookUpdate, session: SessionDep):
    return svc.update_book(session, book_id, body.model_dump(exclude_unset=True))
