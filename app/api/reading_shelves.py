"""Kullanıcıların kişisel okuma rafları API'si."""

from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_member, get_session
from app.api.errors import CatalogError
from app.api.reading_shelves_schemas import ReadingShelfUpdate
from app.db.models import Book
from app.db.reading_logs import ReadingLog
from app.db.reading_shelves import UserBook
from app.db.users import User, UserSession


def calculate_progress(pages_read: int, page_count: int | None) -> float | None:
    """Okunan sayfalardan kitap ilerleme yüzdesini hesaplar."""
    if page_count is None or page_count <= 0:
        return None

    return round(min(100.0, pages_read / page_count * 100), 2)


router = APIRouter(
    prefix="/api/v1/users/me/books",
    tags=["reading-shelves"],
)


@router.get("")
def list_my_books(
    session: Annotated[Session, Depends(get_session)],
    member: Annotated[tuple[User, UserSession], Depends(current_member)],
    status: Annotated[str | None, Query(pattern="^(want|reading|read)$")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    user, _ = member

    conditions = [UserBook.user_id == user.id]

    if status is not None:
        conditions.append(UserBook.status == status)

    total = session.scalar(
        select(func.count()).select_from(UserBook).where(*conditions)
    )

    stmt = (
        select(UserBook, Book)
        .join(Book, UserBook.book_id == Book.id)
        .where(*conditions)
        .order_by(UserBook.updated_at.desc(), UserBook.book_id)
        .limit(limit)
        .offset(offset)
    )

    rows = session.execute(stmt).all()

    book_ids = [book.id for shelf, book in rows]

    pages_by_book = {}

    if book_ids:
        progress_stmt = (
            select(
                ReadingLog.book_id,
                func.sum(ReadingLog.pages_read),
            )
            .where(
                ReadingLog.user_id == user.id,
                ReadingLog.book_id.in_(book_ids),
            )
            .group_by(ReadingLog.book_id)
        )

        pages_by_book = {
            book_id: total_pages
            for book_id, total_pages in session.execute(progress_stmt)
        }



    items = [
        {
            "id": str(book.id),
            "slug": book.slug,
            "title": book.title,
            "authors": book.authors,
            "published_year": book.published_year,
            "category": book.category,
            "page_count": book.page_count,
            "cover_url": book.cover_url,
            "cover_color": book.cover_color,
            "cover_ink": book.cover_ink,
            "cover_pattern": book.cover_pattern,
            "tagline": book.tagline,
            "status": shelf.status,
            "pages_read": pages_by_book.get(book.id, 0),
            "progress_pct": calculate_progress(
                pages_by_book.get(book.id, 0),
                book.page_count,
            ),
            "started_at": shelf.started_at,
            "finished_at": shelf.finished_at,
            "updated_at": shelf.updated_at,
        }
        for shelf, book in rows
    ]


    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }



@router.put("/{book_id}")
def update_my_book(
    book_id: UUID,
    payload: ReadingShelfUpdate,
    response: Response,
    session: Annotated[Session, Depends(get_session)],
    member: Annotated[tuple[User, UserSession], Depends(current_member)],
):
    user, _ = member

    book = session.get(Book, book_id)
    if book is None:
        raise CatalogError(
            404,
            "book_not_found",
            "Kitap bulunamadı.",
        )

    shelf = session.get(UserBook, (user.id, book_id))

    if shelf is None:
        now = datetime.now(timezone.utc)
        shelf = UserBook(
            user_id=user.id,
            book_id=book_id,
            status=payload.status,
            started_at=now if payload.status == "reading" else None,
            finished_at=now if payload.status == "read" else None,
        )
        session.add(shelf)
        response.status_code = 201

    else:
        response.status_code = 200

        # Aynı durum tekrar gönderilmişse veritabanına dokunma.
        if shelf.status == payload.status:
            return {
                "book_id": str(book_id),
                "status": shelf.status,
                "started_at": shelf.started_at,
                "finished_at": shelf.finished_at,
                "updated_at": shelf.updated_at,
            }

        now = datetime.now(timezone.utc)

        if payload.status == "reading" and shelf.started_at is None:
            shelf.started_at = now

        if payload.status == "read":
            shelf.finished_at = now
        else:
            shelf.finished_at = None

        shelf.status = payload.status

    session.commit()

    return {
        "book_id": str(book_id),
        "status": shelf.status,
        "started_at": shelf.started_at,
        "finished_at": shelf.finished_at,
        "updated_at": shelf.updated_at,
        }



@router.delete("/{book_id}", status_code=204)
def delete_my_book(
    book_id: UUID,
    session: Annotated[Session, Depends(get_session)],
    member: Annotated[tuple[User, UserSession], Depends(current_member)],
):
    user, _ = member

    shelf = session.get(UserBook, (user.id, book_id))

    if shelf is not None:
        session.delete(shelf)
        session.commit()

    return Response(status_code=204)
