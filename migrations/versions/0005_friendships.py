"""friendships tablosu (docs/13)

Revision ID: 0005_friendships
Revises: 83f4d16fdbe0
Create Date: 2026-12-14

Tablo ``app/db/friends.py`` ile birebir aynıdır.

Göç sırası: 0003 → 0004_gamification → 83f4d16fdbe0 (okuma rafları) → 0005.
Bu göç ilk olarak 0003 üzerine yazılmıştı; diğer iki göç ``main``e önce
girdiği için zincirin sonuna taşındı. Tek "head" olması
``alembic upgrade head`` için gereklidir.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0005_friendships"
down_revision = "83f4d16fdbe0"
branch_labels = None
depends_on = None

STATUSES = ("pending", "accepted", "blocked")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def upgrade() -> None:
    op.create_table(
        "friendships",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_low_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_low"),
            nullable=False,
        ),
        sa.Column(
            "user_high_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_high"),
            nullable=False,
        ),
        sa.Column(
            "requester_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_requester"),
            nullable=False,
        ),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column(
            "blocked_by_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_friendships_blocked_by"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column("responded_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("user_low_id", "user_high_id", name="uq_friendships_pair"),
        sa.CheckConstraint("user_low_id < user_high_id", name="chk_friendships_order"),
        sa.CheckConstraint(_in("status", STATUSES), name="chk_friendships_status"),
        sa.CheckConstraint(
            "requester_id = user_low_id OR requester_id = user_high_id",
            name="chk_friendships_requester",
        ),
        sa.CheckConstraint(
            "(status = 'blocked' AND blocked_by_id IS NOT NULL"
            " AND (blocked_by_id = user_low_id OR blocked_by_id = user_high_id))"
            " OR (status <> 'blocked' AND blocked_by_id IS NULL)",
            name="chk_friendships_blocked_by",
        ),
        sa.CheckConstraint(
            "status <> 'pending' OR responded_at IS NULL", name="chk_friendships_responded"
        ),
    )
    op.create_index("idx_friendships_low", "friendships", ["user_low_id"])
    op.create_index("idx_friendships_high", "friendships", ["user_high_id"])


def downgrade() -> None:
    op.drop_index("idx_friendships_high", table_name="friendships")
    op.drop_index("idx_friendships_low", table_name="friendships")
    op.drop_table("friendships")
