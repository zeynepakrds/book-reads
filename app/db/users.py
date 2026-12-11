"""``users`` ve ``user_sessions`` tabloları (docs/09 Bölüm 5).

Oyun verisi (XP, seri, rozet) burada DEĞİL, gamification tablolarındadır (docs/04).
PostgreSQL'e özel kısıtlar (düzenli ifade) göç 0003'te eklenir.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import INET
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.auth.rules import AVATAR_ICONS
from app.db.base import Base

IpAddress = INET().with_variant(String(45), "sqlite")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(20), nullable=False)
    email: Mapped[str] = mapped_column(String(254), nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(String(24), nullable=False)
    avatar_color: Mapped[str] = mapped_column(String(7), nullable=False)
    avatar_icon: Mapped[str] = mapped_column(String(20), nullable=False)
    role: Mapped[str] = mapped_column(String(10), nullable=False, default="member")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    #: Web'deki eski kimlik (u-xxxxxxxxxxxx); taşıma bitince kaldırılacak.
    legacy_id: Mapped[str | None] = mapped_column(String(40))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    sessions: Mapped[list[UserSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    __table_args__ = (
        UniqueConstraint("username", name="uq_users_username"),
        UniqueConstraint("email", name="uq_users_email"),
        UniqueConstraint("legacy_id", name="uq_users_legacy_id"),
        CheckConstraint("email = lower(email)", name="chk_users_email_lower"),
        CheckConstraint("password_hash LIKE 'scrypt:%'", name="chk_users_password_hash"),
        CheckConstraint("length(trim(display_name)) >= 2", name="chk_users_display_name"),
        CheckConstraint(_in("avatar_icon", AVATAR_ICONS), name="chk_users_avatar_icon"),
        CheckConstraint(_in("role", ("member", "admin")), name="chk_users_role"),
    )


class UserSession(Base):
    __tablename__ = "user_sessions"

    #: SHA-256(anahtar), hex. Anahtarın kendisi saklanmaz.
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE", name="fk_user_sessions_user"), nullable=False
    )
    kind: Mapped[str] = mapped_column(String(10), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    user_agent: Mapped[str | None] = mapped_column(String(300))
    ip: Mapped[str | None] = mapped_column(IpAddress)

    user: Mapped[User] = relationship(back_populates="sessions")

    __table_args__ = (
        CheckConstraint(_in("kind", ("member", "admin")), name="chk_user_sessions_kind"),
        Index("idx_user_sessions_user", "user_id"),
        Index("idx_user_sessions_expires", "expires_at"),
    )
