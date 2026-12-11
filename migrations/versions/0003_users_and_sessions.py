"""users ve user_sessions tabloları (docs/09)

Revision ID: 0003_users_and_sessions
Revises: 0002_google_source_one_way
Create Date: 2026-12-11

Tablolar ``app/db/users.py`` ile birebir aynıdır. PostgreSQL'de ayrıca kullanıcı
adı, renk ve oturum özeti için düzenli ifade kısıtları eklenir.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_users_and_sessions"
down_revision = "0002_google_source_one_way"
branch_labels = None
depends_on = None

ICONS = ("kedi", "kopek", "tavsan", "sincap", "kus", "balik", "kaplumbaga", "panda", "harf")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    pg = op.get_bind().dialect.name == "postgresql"
    now = sa.text("CURRENT_TIMESTAMP")

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("username", sa.String(20), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("display_name", sa.String(24), nullable=False),
        sa.Column("avatar_color", sa.String(7), nullable=False),
        sa.Column("avatar_icon", sa.String(20), nullable=False),
        sa.Column("role", sa.String(10), nullable=False, server_default="member"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("legacy_id", sa.String(40)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=now),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("email", name="uq_users_email"),
        sa.UniqueConstraint("legacy_id", name="uq_users_legacy_id"),
        sa.CheckConstraint("email = lower(email)", name="chk_users_email_lower"),
        sa.CheckConstraint("password_hash LIKE 'scrypt:%'", name="chk_users_password_hash"),
        sa.CheckConstraint("length(trim(display_name)) >= 2", name="chk_users_display_name"),
        sa.CheckConstraint(_in("avatar_icon", ICONS), name="chk_users_avatar_icon"),
        sa.CheckConstraint(_in("role", ("member", "admin")), name="chk_users_role"),
    )

    op.create_table(
        "user_sessions",
        sa.Column("token_hash", sa.String(64), primary_key=True),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_user_sessions_user"),
            nullable=False,
        ),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("user_agent", sa.String(300)),
        sa.Column("ip", postgresql.INET() if pg else sa.String(45)),
        sa.CheckConstraint(_in("kind", ("member", "admin")), name="chk_user_sessions_kind"),
    )
    op.create_index("idx_user_sessions_user", "user_sessions", ["user_id"])
    op.create_index("idx_user_sessions_expires", "user_sessions", ["expires_at"])

    if pg:
        for table, name, expr in (
            ("users", "chk_users_username_format",
             "username ~ '^[a-z0-9]([a-z0-9_.]{1,18}[a-z0-9])$' AND position('..' in username) = 0"),
            ("users", "chk_users_avatar_color", "avatar_color ~ '^#[0-9a-f]{6}$'"),
            ("user_sessions", "chk_user_sessions_token_hash", "token_hash ~ '^[0-9a-f]{64}$'"),
        ):
            op.create_check_constraint(name, table, expr)


def downgrade() -> None:
    op.drop_index("idx_user_sessions_expires", table_name="user_sessions")
    op.drop_index("idx_user_sessions_user", table_name="user_sessions")
    op.drop_table("user_sessions")
    op.drop_table("users")
