"""quiz_questions, quiz_attempts ve comments tabloları

Revision ID: 0006_quiz_and_comments
Revises: 0005_friendships
Create Date: 2026-12-20

Tablolar ``app/db/content.py`` ile birebir aynıdır. Web'in JSON deposundaki sorular,
quiz turları ve yorumlar buraya taşınır; ilk kurulum verisi ``app/scripts/seed_content.py``
ile yüklenir. Quiz XP'si ayrı bir tabloya değil, ``0004``'teki ``user_completed_quizzes``
ve ``user_gamification`` satırlarına yazılır (``quiz_id`` = ``quiz_attempts.id``).
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0006_quiz_and_comments"
down_revision = "0005_friendships"
branch_labels = None
depends_on = None

QUIZ_MODES = ("tek", "duello")


def _json() -> sa.types.TypeEngine:
    return postgresql.JSONB().with_variant(sa.JSON(), "sqlite")


def _fk(table: str, name: str) -> sa.ForeignKey:
    return sa.ForeignKey(f"{table}.id", ondelete="CASCADE", name=name)


def _ts(name: str, nullable: bool = False) -> sa.Column:
    if nullable:
        return sa.Column(name, sa.DateTime(timezone=True), nullable=True)
    return sa.Column(
        name, sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")
    )


def upgrade() -> None:
    op.create_table(
        "quiz_questions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("book_id", sa.Uuid(), _fk("books", "fk_quiz_questions_book"), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("text", sa.String(300), nullable=False),
        sa.Column("options", _json(), nullable=False),
        sa.Column("correct_index", sa.SmallInteger(), nullable=False),
        sa.Column("explanation", sa.String(400), nullable=False),
        sa.Column("seed_key", sa.String(80), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("seed_key", name="uq_quiz_questions_seed_key"),
        sa.CheckConstraint("correct_index BETWEEN 0 AND 3", name="chk_quiz_questions_correct"),
    )
    op.create_index("idx_quiz_questions_book", "quiz_questions", ["book_id", "position"])

    op.create_table(
        "quiz_attempts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), _fk("users", "fk_quiz_attempts_user"), nullable=False),
        sa.Column("book_id", sa.Uuid(), _fk("books", "fk_quiz_attempts_book"), nullable=False),
        sa.Column("mode", sa.String(10), nullable=False),
        sa.Column("question_ids", _json(), nullable=False),
        sa.Column("current_index", sa.Integer(), nullable=False, server_default="0"),
        _ts("asked_at", nullable=True),
        sa.Column("score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("correct_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("fast_correct", sa.Boolean(), nullable=False, server_default=sa.false()),
        _ts("created_at"),
        _ts("finished_at", nullable=True),
        sa.CheckConstraint(
            f"mode IN ({', '.join(repr(m) for m in QUIZ_MODES)})", name="chk_quiz_attempts_mode"
        ),
        sa.CheckConstraint("current_index >= 0", name="chk_quiz_attempts_index"),
        sa.CheckConstraint("score >= 0 AND correct_count >= 0", name="chk_quiz_attempts_score"),
    )
    op.create_index("idx_quiz_attempts_user", "quiz_attempts", ["user_id", "finished_at"])

    op.create_table(
        "comments",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("book_id", sa.Uuid(), _fk("books", "fk_comments_book"), nullable=False),
        sa.Column("user_id", sa.Uuid(), _fk("users", "fk_comments_user"), nullable=True),
        sa.Column("author_name", sa.String(40), nullable=False),
        sa.Column("author_color", sa.String(7), nullable=False),
        sa.Column("author_icon", sa.String(20), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("likes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("seed_key", sa.String(40), nullable=True),
        _ts("created_at"),
        _ts("updated_at"),
        sa.UniqueConstraint("seed_key", name="uq_comments_seed_key"),
        sa.CheckConstraint("likes >= 0", name="chk_comments_likes"),
    )
    op.create_index("idx_comments_book", "comments", ["book_id", "created_at"])
    op.create_index("idx_comments_user", "comments", ["user_id"])


def downgrade() -> None:
    op.drop_index("idx_comments_user", table_name="comments")
    op.drop_index("idx_comments_book", table_name="comments")
    op.drop_table("comments")
    op.drop_index("idx_quiz_attempts_user", table_name="quiz_attempts")
    op.drop_table("quiz_attempts")
    op.drop_index("idx_quiz_questions_book", table_name="quiz_questions")
    op.drop_table("quiz_questions")
