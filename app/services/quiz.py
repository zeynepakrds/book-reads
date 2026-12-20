"""Quiz soruları ve sunucuda yürütülen quiz turları.

Kurallar web'in ``web/lib/server/quiz.ts`` dosyasından aynen alınmıştır:

* Süre sunucu saatiyle ölçülür; tarayıcıdaki sayaç yalnızca gösterimdir. Her soru için
  ``QUIZ_SECONDS`` saniye ve ağ gecikmesi için ``GRACE`` payı vardır.
* Tarayıcı yalnızca "şu soruya şu şıkkı seçtim" der (``choice = -1``: süre doldu). Puanı sunucu
  hesaplar: doğru cevap ``100 + 2 × kalan saniye``. Puan yalnızca turun gösterimi içindir.
* Her soru bir kez cevaplanır, sıra atlanamaz: cevap, ``current_index`` ve ``asked_at`` üzerinde
  koşullu bir güncellemeyle yazılır; aynı soruya gelen ikinci (ya da eşzamanlı) cevap reddedilir.
* "Sonraki soru" isteği sürenin başladığı andır; ilk sorunun süresi tur başında başlar.

**XP:** web'in ``puan / 4`` formülü KULLANILMAZ. Tur bitince XP oyunlaştırma motorunun kuralıyla
(doğru cevap başına ``quiz_xp_per_correct``, ``config/gamification.yaml``) hesaplanır ve okuma
kayıtlarıyla aynı XP/seviye satırına yazılır (``GamificationService.record_quiz``). Quiz seriyi
etkilemez; seri yalnızca okumayla ilerler.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.books.text import clean_text
from app.db.content import QUIZ_MODES, QuizAttempt, QuizQuestion
from app.db.models import Book
from app.db.users import User
from app.services.auth import aware, field_error
from app.services.books import CatalogError

QUIZ_SECONDS = 20
GRACE = timedelta(milliseconds=1500)
FAST_ANSWER = timedelta(seconds=5)
#: Bitmemiş turlar bu süreden sonra silinir. Bitmiş turlar arkadaş akışı için saklanır.
STALE_ATTEMPT = timedelta(hours=2)


def _error(status: int, code: str, message: str) -> CatalogError:
    return CatalogError(status, code, message)


def public_question(q: QuizQuestion, book_slug: str) -> dict:
    """Tarayıcıya gidecek soru: doğru şık ve açıklama YOK."""
    return {"id": str(q.id), "book_slug": book_slug, "text": q.text, "options": list(q.options)}


def _ordered(stmt):
    return stmt.order_by(QuizQuestion.position, QuizQuestion.created_at, QuizQuestion.id)


def list_public_questions(session: Session, book_slug: str | None = None) -> list[dict]:
    stmt = select(QuizQuestion, Book.slug).join(Book, Book.id == QuizQuestion.book_id)
    if book_slug is not None:
        stmt = stmt.where(Book.slug == book_slug)
    rows = session.execute(_ordered(stmt.order_by(Book.slug))).all()
    return [public_question(q, slug) for q, slug in rows]


def question_counts(session: Session) -> dict[str, int]:
    rows = session.execute(
        select(Book.slug, func.count(QuizQuestion.id))
        .join(QuizQuestion, QuizQuestion.book_id == Book.id)
        .group_by(Book.slug)
    ).all()
    return {slug: int(n) for slug, n in rows}


# --------------------------------------------------------------------------- tur


@dataclass(frozen=True)
class Answered:
    """Bir cevabın sonucu. ``done`` ise tur bitmiştir ve XP'nin yazılması gerekir."""

    attempt: QuizAttempt
    correct: bool
    correct_index: int
    explanation: str
    points: int
    done: bool


def _purge_stale(session: Session, now: datetime) -> None:
    session.execute(
        delete(QuizAttempt).where(
            QuizAttempt.finished_at.is_(None), QuizAttempt.created_at < now - STALE_ATTEMPT
        )
    )


def start_attempt(
    session: Session, user: User, book_slug: str, mode: str, now: datetime
) -> tuple[QuizAttempt, list[dict]]:
    """Kitabın tüm sorularıyla yeni bir tur açar; ilk sorunun süresi hemen başlar."""
    if mode not in QUIZ_MODES:
        raise _error(422, "validation_error", "mode 'tek' ya da 'duello' olmalıdır.")
    book = session.scalars(select(Book).where(Book.slug == book_slug)).first()
    if book is None:
        raise _error(404, "book_not_found", "Kitap bulunamadı.")
    questions = session.scalars(_ordered(select(QuizQuestion).where(QuizQuestion.book_id == book.id))).all()
    if not questions:
        raise _error(404, "no_questions", "Bu kitap için soru bulunamadı.")
    _purge_stale(session, now)
    attempt = QuizAttempt(
        id=uuid.uuid4(),
        user_id=user.id,
        book_id=book.id,
        mode=mode,
        question_ids=[str(q.id) for q in questions],
        current_index=0,
        asked_at=now,
        score=0,
        correct_count=0,
        fast_correct=False,
        created_at=now,
    )
    session.add(attempt)
    session.commit()
    return attempt, [public_question(q, book.slug) for q in questions]


def _own_attempt(session: Session, user: User, attempt_id: uuid.UUID) -> QuizAttempt:
    attempt = session.get(QuizAttempt, attempt_id)
    if attempt is None or attempt.user_id != user.id:
        raise _error(404, "attempt_not_found", "Bu tur bitmiş ya da bulunamadı.")
    return attempt


def open_next_question(session: Session, user: User, attempt_id: uuid.UUID, now: datetime) -> bool:
    """"Sonraki soru"ya basıldığı an: süre sunucuda başlar. Süre zaten işliyorsa değişmez."""
    attempt = _own_attempt(session, user, attempt_id)
    if attempt.finished_at is not None or attempt.current_index >= len(attempt.question_ids):
        return False
    session.execute(
        update(QuizAttempt)
        .where(QuizAttempt.id == attempt.id, QuizAttempt.asked_at.is_(None), QuizAttempt.finished_at.is_(None))
        .values(asked_at=now)
    )
    session.commit()
    return True


def score_answer(asked_at: datetime, now: datetime, choice: int, correct_index: int) -> tuple[bool, int, bool]:
    """``(doğru_mu, puan, hızlı_mı)``. ``choice = -1`` ya da süre aşımı yanlış sayılır."""
    elapsed = now - aware(asked_at)
    timed_out = choice == -1 or elapsed > timedelta(seconds=QUIZ_SECONDS) + GRACE
    correct = not timed_out and choice == correct_index
    counted_ms = max(0.0, (elapsed - GRACE).total_seconds() * 1000)
    seconds_left = max(0, QUIZ_SECONDS - int(counted_ms // 1000))
    points = 100 + seconds_left * 2 if correct else 0
    fast = correct and elapsed <= FAST_ANSWER + GRACE
    return correct, points, fast


def answer(
    session: Session, user: User, attempt_id: uuid.UUID, question_id: str, choice: int, now: datetime
) -> Answered:
    """Sıradaki soruyu bir kez cevaplar. Eşzamanlı ikinci cevap ``already_answered`` alır."""
    attempt = _own_attempt(session, user, attempt_id)
    if attempt.finished_at is not None:
        raise _error(409, "attempt_finished", "Bu tur bitmiş ya da bulunamadı.")
    if attempt.asked_at is None:
        raise _error(409, "already_answered", "Bu soru zaten cevaplandı.")
    index = attempt.current_index
    if index >= len(attempt.question_ids) or attempt.question_ids[index] != question_id:
        raise _error(409, "out_of_order", "Soru sırası uyuşmuyor.")
    question = session.get(QuizQuestion, uuid.UUID(question_id))
    if question is None:
        raise _error(404, "question_not_found", "Soru bulunamadı.")

    correct, points, fast = score_answer(attempt.asked_at, now, choice, question.correct_index)
    done = index + 1 >= len(attempt.question_ids)
    values: dict = {
        "current_index": index + 1,
        "asked_at": None,
        "score": QuizAttempt.score + points,
        "correct_count": QuizAttempt.correct_count + (1 if correct else 0),
        "finished_at": now if done else None,
    }
    if fast:
        values["fast_correct"] = True
    claimed = session.execute(
        update(QuizAttempt)
        .where(
            QuizAttempt.id == attempt.id,
            QuizAttempt.current_index == index,
            QuizAttempt.asked_at.is_not(None),
            QuizAttempt.finished_at.is_(None),
        )
        .values(**values)
        .execution_options(synchronize_session=False)
    ).rowcount
    if claimed != 1:
        session.rollback()
        raise _error(409, "already_answered", "Bu soru zaten cevaplandı.")
    session.refresh(attempt)
    session.commit()
    return Answered(attempt, correct, question.correct_index, question.explanation, points, done)


# --------------------------------------------------------------------------- yönetici

QUESTION_LIMITS = {"text": (5, 300), "option": (1, 120), "explanation": (5, 400)}


def admin_question(q: QuizQuestion, book_slug: str) -> dict:
    """Yönetici görünümü: doğru şık ve açıklama dahil."""
    return {
        **public_question(q, book_slug),
        "correct_index": q.correct_index,
        "explanation": q.explanation,
        "position": q.position,
    }


def _length_problem(value: str, kind: str) -> str | None:
    low, high = QUESTION_LIMITS[kind]
    if not low <= len(value) <= high:
        return f"{low}-{high} karakter olmalı."
    return None


def clean_question(text: str, options: list[str], correct_index: int, explanation: str) -> dict:
    """Soru alanlarını temizler ve doğrular (web'in yönetim formuyla aynı sınırlar)."""
    problems: dict[str, str] = {}
    text = clean_text(text)
    explanation = clean_text(explanation)
    options = [clean_text(o) for o in options]
    if p := _length_problem(text, "text"):
        problems["text"] = p
    if p := _length_problem(explanation, "explanation"):
        problems["explanation"] = p
    if len(options) != 4:
        problems["options"] = "Tam olarak 4 şık olmalı."
    for i, option in enumerate(options):
        if p := _length_problem(option, "option"):
            problems[f"options.{i}"] = p
    if len({o.casefold() for o in options}) != len(options):
        problems["options"] = "Şıklar birbirinden farklı olmalı."
    if not 0 <= correct_index <= 3:
        problems["correct_index"] = "0 ile 3 arasında olmalı."
    if problems:
        raise field_error(422, "validation_error", "Soru doğrulanamadı.", problems)
    return {"text": text, "options": options, "correct_index": correct_index, "explanation": explanation}


def admin_list_questions(session: Session, book_slug: str | None) -> list[dict]:
    stmt = select(QuizQuestion, Book.slug).join(Book, Book.id == QuizQuestion.book_id)
    if book_slug:
        stmt = stmt.where(Book.slug == book_slug)
    return [admin_question(q, slug) for q, slug in session.execute(_ordered(stmt.order_by(Book.slug))).all()]


def admin_create_question(session: Session, book_slug: str, fields: dict) -> dict:
    book = session.scalars(select(Book).where(Book.slug == book_slug)).first()
    if book is None:
        raise _error(404, "book_not_found", "Kitap bulunamadı.")
    data = clean_question(**fields)
    position = session.scalar(
        select(func.coalesce(func.max(QuizQuestion.position), 0)).where(QuizQuestion.book_id == book.id)
    )
    question = QuizQuestion(id=uuid.uuid4(), book_id=book.id, position=int(position or 0) + 1, **data)
    session.add(question)
    session.commit()
    session.refresh(question)
    return admin_question(question, book.slug)


def _question(session: Session, question_id: uuid.UUID) -> QuizQuestion:
    question = session.get(QuizQuestion, question_id)
    if question is None:
        raise _error(404, "question_not_found", "Soru bulunamadı.")
    return question


def admin_update_question(session: Session, question_id: uuid.UUID, changes: dict) -> dict:
    question = _question(session, question_id)
    merged = {
        "text": question.text,
        "options": list(question.options),
        "correct_index": question.correct_index,
        "explanation": question.explanation,
        **{k: v for k, v in changes.items() if v is not None and k != "book_slug"},
    }
    data = clean_question(**merged)
    if changes.get("book_slug"):
        book = session.scalars(select(Book).where(Book.slug == changes["book_slug"])).first()
        if book is None:
            raise _error(404, "book_not_found", "Kitap bulunamadı.")
        question.book_id = book.id
    for key, value in data.items():
        setattr(question, key, value)
    session.commit()
    slug = session.scalar(select(Book.slug).where(Book.id == question.book_id))
    return admin_question(question, slug)


def admin_delete_question(session: Session, question_id: uuid.UUID) -> None:
    session.delete(_question(session, question_id))
    session.commit()
