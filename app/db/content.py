"""Quiz soruları, quiz turları ve kitap yorumları (göç ``0006_quiz_and_comments``).

Web'in JSON deposundaki ``questions``, ``quizAttempts`` ve ``comments`` alanlarının
karşılığıdır. Kurallar:

* **Soru:** dört şık, doğru şıkkın sırası (0-3) ve açıklama. Doğru şık ve açıklama yalnızca
  cevaptan sonra ya da yönetici uçlarında döner.
* **Quiz turu:** sorular tur başında sabitlenir (``question_ids``). Süre sunucu saatiyle ölçülür
  (``asked_at``); her soru tek kez cevaplanır (``current_index`` + ``asked_at IS NOT NULL``
  koşullu güncelleme). Bitmiş turlar arkadaş akışı için saklanır.
* **Yorum:** üyenin yazdığı yorumda ad/renk/simge üyenin GÜNCEL profilinden gelir; ``author_*``
  sütunları yalnızca üyesiz (ilk kurulum ya da yönetici) yorumlar için kullanılır.

``seed_key``, web'deki eski kimliği (ör. ``1984-1``, ``c3``) tutar; tohum betiği bununla
tekrar çalıştırılabilir (aynı kaydı ikinci kez eklemez).
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

JsonList = JSONB().with_variant(JSON(), "sqlite")

QUIZ_MODES = ("tek", "duello")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _now_column() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())


class QuizQuestion(Base):
    __tablename__ = "quiz_questions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("books.id", ondelete="CASCADE", name="fk_quiz_questions_book"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text: Mapped[str] = mapped_column(String(300), nullable=False)
    options: Mapped[list[str]] = mapped_column(JsonList, nullable=False)
    correct_index: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    explanation: Mapped[str] = mapped_column(String(400), nullable=False)
    seed_key: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("seed_key", name="uq_quiz_questions_seed_key"),
        CheckConstraint("correct_index BETWEEN 0 AND 3", name="chk_quiz_questions_correct"),
        Index("idx_quiz_questions_book", "book_id", "position"),
    )


class QuizAttempt(Base):
    __tablename__ = "quiz_attempts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE", name="fk_quiz_attempts_user"), nullable=False
    )
    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("books.id", ondelete="CASCADE", name="fk_quiz_attempts_book"), nullable=False
    )
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    question_ids: Mapped[list[str]] = mapped_column(JsonList, nullable=False)
    current_index: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    fast_correct: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = _now_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    __table_args__ = (
        CheckConstraint(_in("mode", QUIZ_MODES), name="chk_quiz_attempts_mode"),
        CheckConstraint("current_index >= 0", name="chk_quiz_attempts_index"),
        CheckConstraint("score >= 0 AND correct_count >= 0", name="chk_quiz_attempts_score"),
        Index("idx_quiz_attempts_user", "user_id", "finished_at"),
    )


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    book_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("books.id", ondelete="CASCADE", name="fk_comments_book"), nullable=False
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE", name="fk_comments_user")
    )
    author_name: Mapped[str] = mapped_column(String(40), nullable=False)
    author_color: Mapped[str] = mapped_column(String(7), nullable=False)
    author_icon: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text, nullable=False)
    likes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    seed_key: Mapped[str | None] = mapped_column(String(40))
    created_at: Mapped[datetime] = _now_column()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )

    __table_args__ = (
        UniqueConstraint("seed_key", name="uq_comments_seed_key"),
        CheckConstraint("likes >= 0", name="chk_comments_likes"),
        Index("idx_comments_book", "book_id", "created_at"),
        Index("idx_comments_user", "user_id"),
    )
