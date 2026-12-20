
"""Kullanıcının okuma geçmişini listeleyen API."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import current_member, get_session
from app.db.reading_logs import ReadingLog
from app.db.users import User, UserSession

router = APIRouter(
    prefix="/api/v1/reading-logs",
    tags=["reading-logs"],
)


@router.get("")
def list_reading_logs(
    session: Annotated[Session, Depends(get_session)],
    member: Annotated[tuple[User, UserSession], Depends(current_member)],
    book_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    user, _ = member

    conditions = [ReadingLog.user_id == user.id]

    if book_id is not None:
        conditions.append(ReadingLog.book_id == book_id)

    total = session.scalar(
        select(func.count())
        .select_from(ReadingLog)
        .where(*conditions)
    )

    stmt = (
        select(ReadingLog)
        .where(*conditions)
        .order_by(
            ReadingLog.created_at.desc(),
            ReadingLog.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    )

    logs = session.scalars(stmt).all()

    items = [
        {
            "id": str(log.id),
            "book_id": str(log.book_id),
            "pages_read": log.pages_read,
            "effective_date": log.effective_date,
            "created_at": log.created_at,
        }
        for log in logs
    ]

    return {
        "items": items,
        "total": total,
        "limit": limit,
        "offset": offset,
    }
