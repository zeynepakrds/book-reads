"""
BookReads Gamification — Uygulama Servisi

Bir okuma kaydı geldiğinde çekirdek motoru (`app.core.gamification`) tetikler ve tüm
sonuçları TEK atomik işlemde kaydeder. İş akışı `docs/04_database_schema_contract.md`
Bölüm 5'te tanımlıdır:

  1. kullanıcıyı kilitle            5. okuma XP'si
  2. Idempotency-Key tekrarı mı?    6. streak güncelle
  3. kitabı doğrula                 7. kitap bitti mi?
  4. etkin tarihi hesapla           8. toplamlar, seviye ve kayıtlar

Servis veritabanını tanımaz; yalnızca `GamificationRepository` arayüzünü kullanır.
"""
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import date, datetime, timezone
from typing import Any

from app.core.gamification.constants import MAX_PAGES_PER_REQUEST
from app.core.gamification.level_engine import (
    calculate_level,
    did_level_up,
    levels_gained,
)
from app.core.gamification.streak_engine import (
    StreakState,
    StreakUpdate,
    compute_effective_date,
    settle_until,
    update_streak,
)
from app.core.gamification.xp_engine import (
    calculate_book_completion_xp,
    calculate_quiz_xp,
    calculate_reading_xp,
)

from .errors import (
    BookAlreadyCompletedError,
    BookNotFoundError,
    IdempotencyConflictError,
    InvalidRequestError,
    PagesExceedBookLengthError,
)
from .models import (
    BookRecord,
    DailyProgressRecord,
    QuizResult,
    ReadingEvent,
    ReadingLogCommand,
    ReadingOutcome,
    UserGamificationRecord,
)
from .ports import GamificationRepository, GamificationTransaction


def canonical_uuid(value: object, field: str) -> str:
    """UUID'yi küçük harfli standart metne çevirir; geçersizse InvalidRequestError fırlatır."""
    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError) as exc:
        raise InvalidRequestError(f"{field} geçerli bir UUID olmalıdır.", field) from exc


def validate_command(command: ReadingLogCommand) -> ReadingLogCommand:
    """Komutun alanlarını doğrular ve kimlikleri kanonik biçime çevirir."""
    pages = command.pages_read
    if isinstance(pages, bool) or not isinstance(pages, int):
        raise InvalidRequestError("pages_read bir tam sayı olmalıdır.", "pages_read")
    if not 1 <= pages <= MAX_PAGES_PER_REQUEST:
        raise InvalidRequestError(
            f"pages_read 1 ile {MAX_PAGES_PER_REQUEST} arasında olmalıdır.", "pages_read")
    log_id = canonical_uuid(command.reading_log_id, "reading_log_id") if command.reading_log_id else None
    return replace(
        command,
        user_id=canonical_uuid(command.user_id, "user_id"),
        book_id=canonical_uuid(command.book_id, "book_id"),
        idempotency_key=canonical_uuid(command.idempotency_key, "idempotency_key"),
        reading_log_id=log_id,
    )


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _new_id() -> str:
    return str(uuid.uuid4())


class GamificationService:
    """Okuma kaydı → XP, streak ve seviye güncellemesi (tek atomik işlem)."""

    def __init__(
        self,
        repository: GamificationRepository,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._repository = repository
        self._clock = clock or _utc_now
        self._new_id = id_factory or _new_id

    def record_reading(self, command: ReadingLogCommand) -> ReadingOutcome:
        """
        Bir okuma kaydını işler.

        Args:
            command: Kimliği doğrulanmış kullanıcının okuma isteği.

        Returns:
            ReadingOutcome: API yanıt gövdesi ve yanıtın bir tekrar olup olmadığı.

        Raises:
            InvalidRequestError: Alanlar geçersizse.
            UserNotFoundError: Kullanıcı yoksa.
            BookNotFoundError: Kitap katalogda yoksa.
            BookAlreadyCompletedError: Kitap daha önce bitirilmişse.
            PagesExceedBookLengthError: Toplam sayfa kitabın sayfasını aşarsa.
            IdempotencyConflictError: Aynı anahtar farklı bir istekle kullanılırsa.
        """
        command = validate_command(command)
        with self._repository.transaction() as tx:
            user = tx.lock_user_state(command.user_id)
            replay = self._find_replay(tx, command)
            if replay is not None:
                return replay
            book, pages_before = self._check_book(tx, command)

            effective_date = compute_effective_date(
                self._clock(), user.timezone, tx.get_last_effective_date(command.user_id))
            streak_state = StreakState(
                user.current_streak, user.longest_streak, user.freeze_credits, user.streak_settled_through)
            progress = self._load_progress(tx, user, streak_state, effective_date)

            xp = calculate_reading_xp(
                command.pages_read, progress.daily_target_snapshot,
                progress.pages_total, progress.streak_before)
            pages_total = progress.pages_total + command.pages_read
            update = update_streak(streak_state, effective_date, pages_total)
            book_xp = self._complete_book(tx, command, book, pages_before)

            earned = xp["reading_total_xp"] + book_xp
            new_total_xp = user.total_xp + earned
            level = calculate_level(new_total_xp)

            tx.save_daily_progress(replace(
                progress, pages_total=pages_total, qualified=progress.qualified or update.is_extended))
            tx.add_streak_events(command.user_id, update.freeze_days, update.reset_days)
            tx.save_user_state(replace(
                user,
                total_xp=new_total_xp,
                current_level=level.level,
                xp_to_next_level=level.xp_to_next_level,
                level_progress_pct=level.progress_pct,
                current_streak=update.state.current_streak,
                longest_streak=update.state.longest_streak,
                freeze_credits=update.state.freeze_credits,
                streak_settled_through=update.state.settled_through,
            ))

            event_id = command.reading_log_id or self._new_id()
            body = build_response_body(
                event_id=event_id,
                command=command,
                effective_date=effective_date,
                xp=(xp["base_xp"], xp["target_bonus_xp"], xp["streak_multiplier_xp"], book_xp, earned),
                new_total_xp=new_total_xp,
                level=(level.level, level.xp_to_next_level, level.progress_pct),
                leveled=(did_level_up(user.total_xp, new_total_xp), levels_gained(user.total_xp, new_total_xp)),
                update=update,
                book_completed=pages_before + command.pages_read == book.pages,
            )
            tx.insert_event(ReadingEvent(
                id=event_id,
                user_id=command.user_id,
                book_id=command.book_id,
                idempotency_key=command.idempotency_key,
                effective_date=effective_date,
                pages_read=command.pages_read,
                base_xp=xp["base_xp"],
                target_bonus_xp=xp["target_bonus_xp"],
                streak_multiplier_xp=xp["streak_multiplier_xp"],
                book_completion_xp=book_xp,
                total_earned_xp=earned,
                is_streak_extended=update.is_extended,
                response=body,
                reading_log_id=command.reading_log_id,
            ))
            return ReadingOutcome(body=body, replayed=False)

    def record_quiz(self, user_id: str, quiz_id: str, correct_answers: int, total_questions: int) -> QuizResult:
        """
        Bitmiş bir quiz turunun XP'sini (`calculate_quiz_xp`, doğru cevap başına sabit XP) okuma
        kayıtlarıyla aynı XP/seviye satırına, tek atomik işlemde yazar. Seriyi etkilemez: seri yalnızca
        okumayla ilerler. Aynı tur ikinci kez gelirse XP verilmez (`recorded=False`).

        Raises:
            InvalidRequestError: Kimlikler UUID değilse veya soru sayıları geçersizse.
            UserNotFoundError: Kullanıcı yoksa.
        """
        user_id = canonical_uuid(user_id, "user_id")
        quiz_id = canonical_uuid(quiz_id, "quiz_id")
        if total_questions <= 0:
            raise InvalidRequestError("Quiz en az bir soru içermelidir.", "total_questions")
        try:
            awarded = calculate_quiz_xp(correct_answers, total_questions)
        except ValueError as exc:
            raise InvalidRequestError(str(exc), "correct_answers") from exc
        with self._repository.transaction() as tx:
            user = tx.lock_user_state(user_id)
            inserted = tx.insert_quiz_completion(user_id, quiz_id, correct_answers, total_questions, awarded)
            if not inserted:
                return QuizResult(0, user.total_xp, user.current_level, False, recorded=False)
            new_total = user.total_xp + awarded
            level = calculate_level(new_total)
            tx.save_user_state(replace(
                user, total_xp=new_total, current_level=level.level,
                xp_to_next_level=level.xp_to_next_level, level_progress_pct=level.progress_pct))
            return QuizResult(awarded, new_total, level.level, did_level_up(user.total_xp, new_total), recorded=True)

    # ─── yardımcı adımlar ─────────────────────────────────────────
    @staticmethod
    def _find_replay(tx: GamificationTransaction, command: ReadingLogCommand) -> ReadingOutcome | None:
        existing = tx.find_event(command.user_id, command.idempotency_key)
        if existing is None:
            return None
        if existing.book_id != command.book_id or existing.pages_read != command.pages_read:
            raise IdempotencyConflictError(
                "Bu Idempotency-Key farklı bir istek için daha önce kullanıldı.", "Idempotency-Key")
        return ReadingOutcome(body=existing.response, replayed=True)

    @staticmethod
    def _check_book(tx: GamificationTransaction, command: ReadingLogCommand) -> tuple[BookRecord, int]:
        book = tx.get_book(command.book_id)
        if book is None:
            raise BookNotFoundError("Kitap bulunamadı.", "book_id")
        if tx.is_book_completed(command.user_id, command.book_id):
            raise BookAlreadyCompletedError("Bu kitap daha önce bitirilmiş.", "book_id")
        pages_before = tx.sum_book_pages(command.user_id, command.book_id)
        if pages_before + command.pages_read > book.pages:
            raise PagesExceedBookLengthError(
                f"Toplam sayfa kitabın sayfa sayısını ({book.pages}) aşıyor.", "pages_read")
        return book, pages_before

    @staticmethod
    def _load_progress(
        tx: GamificationTransaction,
        user: UserGamificationRecord,
        streak_state: StreakState,
        effective_date: date,
    ) -> DailyProgressRecord:
        existing = tx.get_daily_progress(user.user_id, effective_date)
        if existing is not None:
            return existing
        settled, _ = settle_until(streak_state, effective_date)
        return DailyProgressRecord(
            user_id=user.user_id,
            effective_date=effective_date,
            daily_target_snapshot=user.daily_target_pages,
            streak_before=settled.current_streak,
        )

    @staticmethod
    def _complete_book(
        tx: GamificationTransaction, command: ReadingLogCommand, book: BookRecord, pages_before: int,
    ) -> int:
        if pages_before + command.pages_read != book.pages:
            return 0
        awarded = calculate_book_completion_xp(book.pages)
        inserted = tx.insert_book_completion(command.user_id, command.book_id, book.pages, awarded)
        return awarded if inserted else 0


def build_response_body(
    *,
    event_id: str,
    command: ReadingLogCommand,
    effective_date: date,
    xp: tuple[int, int, int, int, int],
    new_total_xp: int,
    level: tuple[int, int, float],
    leveled: tuple[bool, int],
    update: StreakUpdate,
    book_completed: bool,
) -> dict[str, Any]:
    """
    API yanıt gövdesini kurar. Yol haritasındaki düz alanlar (earned_xp, new_streak, leveled_up,
    xp_to_next_level) ön yüzün kutlama animasyonu içindir; ayrıntılar iç içe bölümlerdedir.
    """
    base, target, streak_bonus, book_xp, earned = xp
    level_number, to_next, progress = level
    leveled_up, gained = leveled
    return {
        "status": "success",
        "reading_log_id": event_id,
        "effective_date": effective_date.isoformat(),
        "earned_xp": earned,
        "new_streak": update.state.current_streak,
        "is_streak_extended": update.is_extended,
        "leveled_up": leveled_up,
        "current_level": level_number,
        "xp_to_next_level": to_next,
        "xp_summary": {
            "base_xp": base,
            "target_bonus_xp": target,
            "streak_multiplier_xp": streak_bonus,
            "book_completion_xp": book_xp,
            "total_earned_xp": earned,
        },
        "gamification_state": {
            "total_xp": new_total_xp,
            "current_level": level_number,
            "leveled_up": leveled_up,
            "levels_gained": gained,
            "xp_to_next_level": to_next,
            "level_progress_pct": progress,
            "current_streak": update.state.current_streak,
            "longest_streak": update.state.longest_streak,
            "is_streak_extended": update.is_extended,
            "freeze_days_consumed": [d.isoformat() for d in update.freeze_days],
            "remaining_freeze_credits": update.freeze_credits_available,
        },
        "book": {"book_id": command.book_id, "completed": book_completed},
    }
