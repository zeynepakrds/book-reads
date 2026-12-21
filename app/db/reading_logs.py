
"""Oyunlaştırma okuma kayıtları için SQLAlchemy modeli."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class ReadingLog(Base):
    __tablename__ = "gamification_reading_events"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "idempotency_key",
            name="uq_reading_events_idempotency",
        ),
        CheckConstraint(
            "pages_read BETWEEN 1 AND 1000",
            name="chk_gre_pages_read",
        ),
        CheckConstraint("base_xp >= 0", name="chk_gre_base_xp"),
        CheckConstraint(
            "target_bonus_xp >= 0",
            name="chk_gre_target_bonus_xp",
        ),
        CheckConstraint(
            "streak_multiplier_xp >= 0",
            name="chk_gre_streak_xp",
        ),
        CheckConstraint(
            "book_completion_xp >= 0",
            name="chk_gre_completion_xp",
        ),
        CheckConstraint(
            "total_earned_xp >= 0",
            name="chk_gre_total_xp",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("books.id", ondelete="RESTRICT"),
        nullable=False,
    )

    reading_log_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        nullable=True,
    )

    idempotency_key: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
    )

    effective_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    pages_read: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    base_xp: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    target_bonus_xp: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    streak_multiplier_xp: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    book_completion_xp: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    total_earned_xp: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default="0",
    )

    is_streak_extended: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        server_default=false(),
    )

    response_snapshot: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("CURRENT_TIMESTAMP"),
    )