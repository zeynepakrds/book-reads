"""Oyunlaştırma tabloları (docs/04 sürüm 2, docs/12)

Revision ID: 0004_gamification
Revises: 0003_users_and_sessions
Create Date: 2026-12-13

``db/migrations/005_gamification.sql`` dosyasının Alembic karşılığıdır: aynı tablolar,
sütunlar, varsayılanlar, kısıtlar ve indeksler. Böylece ``alembic upgrade head`` tüm
şemayı tek komutla kurar ve ``downgrade`` bu tabloları ``users``/``books``'tan önce siler.
İkisinin aynı kaldığı ``tests/test_books/test_gamification_wiring.py`` ile denetlenir.

SQLite'ta (yerel geliştirme ve testler) ``JSONB`` yerine ``JSON``, ``BIGSERIAL`` yerine
``INTEGER`` otomatik artan anahtar kullanılır.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_gamification"
down_revision = "0003_users_and_sessions"
branch_labels = None
depends_on = None

TABLES = (
    "user_gamification",
    "user_daily_progress",
    "streak_events",
    "gamification_reading_events",
    "user_completed_books",
    "user_completed_quizzes",
)


def _user_fk() -> sa.ForeignKey:
    return sa.ForeignKey("users.id", ondelete="CASCADE")


def _book_fk() -> sa.ForeignKey:
    return sa.ForeignKey("books.id", ondelete="RESTRICT")


def upgrade() -> None:
    now = sa.text("CURRENT_TIMESTAMP")
    serial = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    snapshot = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
    tstz = sa.DateTime(timezone=True)

    op.create_table(
        "user_gamification",
        sa.Column("user_id", sa.Uuid(), _user_fk(), primary_key=True),
        sa.Column(
            "timezone", sa.String(50), nullable=False, server_default="Europe/Istanbul"
        ),
        sa.Column("timezone_changed_at", tstz, nullable=True),
        sa.Column(
            "daily_target_pages", sa.Integer(), nullable=False, server_default="20"
        ),
        sa.Column("total_xp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("current_level", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "xp_to_next_level", sa.Integer(), nullable=False, server_default="100"
        ),
        sa.Column(
            "level_progress_pct",
            sa.Numeric(5, 2),
            nullable=False,
            server_default="0.00",
        ),
        sa.Column("current_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("longest_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("freeze_credits", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("streak_settled_through", sa.Date(), nullable=True),
        sa.Column("created_at", tstz, nullable=False, server_default=now),
        sa.Column("updated_at", tstz, nullable=False, server_default=now),
        sa.CheckConstraint(
            "daily_target_pages BETWEEN 1 AND 500", name="chk_ug_daily_target"
        ),
        sa.CheckConstraint("total_xp >= 0", name="chk_ug_total_xp"),
        sa.CheckConstraint("current_level >= 1", name="chk_ug_level"),
        sa.CheckConstraint("xp_to_next_level >= 0", name="chk_ug_xp_to_next"),
        sa.CheckConstraint(
            "level_progress_pct >= 0 AND level_progress_pct <= 100",
            name="chk_ug_progress",
        ),
        sa.CheckConstraint("current_streak >= 0", name="chk_ug_current_streak"),
        sa.CheckConstraint("longest_streak >= 0", name="chk_ug_longest_streak"),
        sa.CheckConstraint("freeze_credits BETWEEN 0 AND 1", name="chk_ug_freeze"),
    )
    op.create_index(
        "idx_user_gamification_total_xp",
        "user_gamification",
        [sa.text("total_xp DESC")],
    )
    op.create_index(
        "idx_user_gamification_current_streak",
        "user_gamification",
        [sa.text("current_streak DESC")],
    )

    op.create_table(
        "user_daily_progress",
        sa.Column("user_id", sa.Uuid(), _user_fk(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("daily_target_snapshot", sa.Integer(), nullable=False),
        sa.Column("streak_before", sa.Integer(), nullable=False),
        sa.Column("pages_total", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("qualified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.PrimaryKeyConstraint("user_id", "effective_date"),
        sa.CheckConstraint(
            "daily_target_snapshot BETWEEN 1 AND 500", name="chk_udp_target"
        ),
        sa.CheckConstraint("streak_before >= 0", name="chk_udp_streak_before"),
        sa.CheckConstraint("pages_total >= 0", name="chk_udp_pages_total"),
    )

    op.create_table(
        "streak_events",
        sa.Column("user_id", sa.Uuid(), _user_fk(), nullable=False),
        sa.Column("event_date", sa.Date(), nullable=False),
        sa.Column("event_type", sa.String(10), nullable=False),
        sa.PrimaryKeyConstraint("user_id", "event_date"),
        sa.CheckConstraint(
            "event_type IN ('freeze', 'break')", name="chk_streak_events_type"
        ),
    )

    op.create_table(
        "gamification_reading_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), _user_fk(), nullable=False),
        sa.Column("book_id", sa.Uuid(), _book_fk(), nullable=False),
        sa.Column("reading_log_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.Uuid(), nullable=False),
        sa.Column("effective_date", sa.Date(), nullable=False),
        sa.Column("pages_read", sa.Integer(), nullable=False),
        sa.Column("base_xp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("target_bonus_xp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "streak_multiplier_xp", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column(
            "book_completion_xp", sa.Integer(), nullable=False, server_default="0"
        ),
        sa.Column("total_earned_xp", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "is_streak_extended",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
        sa.Column("response_snapshot", snapshot, nullable=False),
        sa.Column("created_at", tstz, nullable=False, server_default=now),
        sa.UniqueConstraint(
            "user_id", "idempotency_key", name="uq_reading_events_idempotency"
        ),
        sa.CheckConstraint("pages_read BETWEEN 1 AND 1000", name="chk_gre_pages_read"),
        sa.CheckConstraint("base_xp >= 0", name="chk_gre_base_xp"),
        sa.CheckConstraint("target_bonus_xp >= 0", name="chk_gre_target_bonus_xp"),
        sa.CheckConstraint("streak_multiplier_xp >= 0", name="chk_gre_streak_xp"),
        sa.CheckConstraint("book_completion_xp >= 0", name="chk_gre_completion_xp"),
        sa.CheckConstraint("total_earned_xp >= 0", name="chk_gre_total_xp"),
    )
    op.create_index(
        "idx_reading_events_user_book",
        "gamification_reading_events",
        ["user_id", "book_id"],
    )

    op.create_table(
        "user_completed_books",
        sa.Column("id", serial, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(), _user_fk(), nullable=False),
        sa.Column("book_id", sa.Uuid(), _book_fk(), nullable=False),
        sa.Column("book_pages", sa.Integer(), nullable=False),
        sa.Column("awarded_xp", sa.Integer(), nullable=False),
        sa.Column("completed_at", tstz, nullable=False, server_default=now),
        sa.UniqueConstraint("user_id", "book_id", name="uq_user_book_completion"),
        sa.CheckConstraint("book_pages > 0", name="chk_ucb_book_pages"),
        sa.CheckConstraint("awarded_xp >= 0", name="chk_ucb_awarded_xp"),
    )

    op.create_table(
        "user_completed_quizzes",
        sa.Column("id", serial, primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Uuid(), _user_fk(), nullable=False),
        sa.Column("quiz_id", sa.Uuid(), nullable=False),
        sa.Column("correct_answers", sa.Integer(), nullable=False),
        sa.Column("total_questions", sa.Integer(), nullable=False),
        sa.Column("awarded_xp", sa.Integer(), nullable=False),
        sa.Column("completed_at", tstz, nullable=False, server_default=now),
        sa.UniqueConstraint("user_id", "quiz_id", name="uq_user_quiz_completion"),
        sa.CheckConstraint("correct_answers >= 0", name="chk_ucq_correct"),
        sa.CheckConstraint("total_questions > 0", name="chk_ucq_total"),
        sa.CheckConstraint("awarded_xp >= 0", name="chk_ucq_awarded_xp"),
        sa.CheckConstraint(
            "correct_answers <= total_questions", name="chk_quiz_correct_le_total"
        ),
    )


def downgrade() -> None:
    op.drop_index(
        "idx_reading_events_user_book", table_name="gamification_reading_events"
    )
    op.drop_index(
        "idx_user_gamification_current_streak", table_name="user_gamification"
    )
    op.drop_index("idx_user_gamification_total_xp", table_name="user_gamification")
    for table in reversed(TABLES):
        op.drop_table(table)
