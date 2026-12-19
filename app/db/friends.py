"""``friendships`` tablosu (docs/13 Bölüm 2).

Her kullanıcı çifti için TEK satır tutulur ve kimlikler sıralı yazılır
(``user_low_id < user_high_id``). Bu kural uygulama koduna bırakılmaz;
benzersizlik ve sıra kısıtları veritabanında da vardır, böylece iki istek
aynı anda gelse bile ikinci satır açılamaz.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.friends.rules import STATUSES
from app.db.base import Base
from app.db.users import User


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class Friendship(Base):
    __tablename__ = "friendships"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)

    #: Çiftin küçük kimliği. Sıra ``app.core.friends.pair_of`` ile belirlenir.
    user_low_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_low"), nullable=False
    )
    user_high_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_high"), nullable=False
    )
    #: İsteği gönderen taraf; çiftin iki üyesinden biridir.
    requester_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_requester"),
        nullable=False,
    )
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="pending")
    #: Engelleyen taraf. Yalnızca ``status = 'blocked'`` iken doludur.
    blocked_by_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_blocked_by")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    #: Kabul ya da engelleme anı. ``pending`` iken boştur.
    responded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    user_low: Mapped[User] = relationship(foreign_keys=[user_low_id])
    user_high: Mapped[User] = relationship(foreign_keys=[user_high_id])

    __table_args__ = (
        UniqueConstraint("user_low_id", "user_high_id", name="uq_friendships_pair"),
        CheckConstraint("user_low_id < user_high_id", name="chk_friendships_order"),
        CheckConstraint(_in("status", STATUSES), name="chk_friendships_status"),
        CheckConstraint(
            "requester_id = user_low_id OR requester_id = user_high_id",
            name="chk_friendships_requester",
        ),
        CheckConstraint(
            "(status = 'blocked' AND blocked_by_id IS NOT NULL"
            " AND (blocked_by_id = user_low_id OR blocked_by_id = user_high_id))"
            " OR (status <> 'blocked' AND blocked_by_id IS NULL)",
            name="chk_friendships_blocked_by",
        ),
        CheckConstraint(
            "status <> 'pending' OR responded_at IS NULL", name="chk_friendships_responded"
        ),
        Index("idx_friendships_low", "user_low_id"),
        Index("idx_friendships_high", "user_high_id"),
    )
