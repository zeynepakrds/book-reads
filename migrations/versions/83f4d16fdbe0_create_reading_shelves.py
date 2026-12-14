"""create reading shelves

Revision ID: 83f4d16fdbe0
Revises: 0003_users_and_sessions
Create Date: 2026-12-14 13:18:58.671915
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = '83f4d16fdbe0'
down_revision = '0003_users_and_sessions'
branch_labels = None
depends_on = None



def upgrade() -> None:
    op.create_table(
        "user_books",
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "book_id",
            sa.Uuid(),
            sa.ForeignKey("books.id", ondelete="RESTRICT"),
            primary_key=True,
        ),
        sa.Column(
            "status",
            sa.String(10),
            nullable=False,
            server_default="want",
        ),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(timezone=True),
            nullable=True,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
        ),
        sa.CheckConstraint(
            "status IN ('want', 'reading', 'read')",
            name="chk_user_books_status",
        ),
        sa.CheckConstraint(
            "status = 'read' OR finished_at IS NULL",
            name="chk_user_books_finished_status",
        ),
        sa.CheckConstraint(
            "started_at IS NULL OR finished_at IS NULL OR finished_at >= started_at",
            name="chk_user_books_dates",
        ),
    )


def downgrade() -> None:
    op.drop_table("user_books")
