"""
BookReads Gamification — Bellek İçi Repository (testler ve yerel deneme için)

Gerçek bir veritabanı gerektirmez. `transaction()` bloğu bir kilit altında çalışır ve hata
olursa tüm değişiklikleri geri alır (rollback); böylece servisin atomikliği test edilebilir.
"""
import copy
import threading
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import date

from .errors import UserNotFoundError
from .models import (
    BookRecord,
    DailyProgressRecord,
    ReadingEvent,
    UserGamificationRecord,
)


@dataclass
class _Data:
    users: set[str] = field(default_factory=set)
    books: dict[str, int] = field(default_factory=dict)
    states: dict[str, UserGamificationRecord] = field(default_factory=dict)
    progress: dict[tuple[str, date], DailyProgressRecord] = field(default_factory=dict)
    events: dict[tuple[str, str], ReadingEvent] = field(default_factory=dict)
    completed_books: dict[tuple[str, str], int] = field(default_factory=dict)
    streak_events: dict[tuple[str, date], str] = field(default_factory=dict)
    completed_quizzes: dict[tuple[str, str], int] = field(default_factory=dict)


class MemoryGamificationRepository:
    """`GamificationRepository` arayüzünün bellek içi uygulaması."""

    def __init__(self) -> None:
        self._data = _Data()
        self._lock = threading.RLock()

    # ─── test için veri hazırlama ve okuma ────────────────────────
    def add_user(self, user_id: str, state: UserGamificationRecord | None = None) -> None:
        """Kullanıcıyı kaydeder; `state` verilirse oyunlaştırma satırı hazır gelir."""
        with self._lock:
            self._data.users.add(user_id)
            if state is not None:
                self._data.states[user_id] = state

    def add_book(self, book_id: str, pages: int) -> None:
        """Kitabı kataloğa ekler."""
        with self._lock:
            self._data.books[book_id] = pages

    def user_state(self, user_id: str) -> UserGamificationRecord | None:
        """Kullanıcının mevcut oyunlaştırma satırı."""
        return self._data.states.get(user_id)

    def event_count(self, user_id: str) -> int:
        """Kullanıcının kayıtlı okuma olayı sayısı."""
        return sum(1 for (uid, _key) in self._data.events if uid == user_id)

    def streak_event_list(self, user_id: str) -> list[tuple[str, str]]:
        """Kullanıcının (tarih, tür) streak olayları, tarihe göre sıralı."""
        return sorted((d.isoformat(), kind) for (uid, d), kind in self._data.streak_events.items() if uid == user_id)

    def completed_book_ids(self, user_id: str) -> list[str]:
        """Kullanıcının bitirdiği kitapların kimlikleri."""
        return sorted(book for (uid, book) in self._data.completed_books if uid == user_id)

    def progress_for(self, user_id: str, effective_date: date) -> DailyProgressRecord | None:
        """Bir günün ilerleme satırı."""
        return self._data.progress.get((user_id, effective_date))

    def snapshot(self) -> _Data:
        """Tüm verinin bir kopyası (atomiklik karşılaştırmaları için)."""
        with self._lock:
            return copy.deepcopy(self._data)

    # ─── işlem yönetimi ───────────────────────────────────────────
    @contextmanager
    def transaction(self) -> Iterator["_MemoryTransaction"]:
        """Kilit altında çalışan, hata durumunda geri alan işlem."""
        with self._lock:
            backup = copy.deepcopy(self._data)
            try:
                yield _MemoryTransaction(self._data)
            except BaseException:
                self._data = backup
                raise


class _MemoryTransaction:
    def __init__(self, data: _Data) -> None:
        self._d = data

    def lock_user_state(self, user_id: str) -> UserGamificationRecord:
        if user_id not in self._d.users:
            raise UserNotFoundError("Kullanıcı bulunamadı.", "user_id")
        return self._d.states.setdefault(user_id, UserGamificationRecord(user_id=user_id))

    def find_event(self, user_id: str, idempotency_key: str) -> ReadingEvent | None:
        return self._d.events.get((user_id, idempotency_key))

    def get_book(self, book_id: str) -> BookRecord | None:
        pages = self._d.books.get(book_id)
        return None if pages is None else BookRecord(book_id, pages)

    def is_book_completed(self, user_id: str, book_id: str) -> bool:
        return (user_id, book_id) in self._d.completed_books

    def sum_book_pages(self, user_id: str, book_id: str) -> int:
        return sum(e.pages_read for e in self._d.events.values()
                   if e.user_id == user_id and e.book_id == book_id)

    def get_last_effective_date(self, user_id: str) -> date | None:
        days = [d for (uid, d) in self._d.progress if uid == user_id]
        return max(days) if days else None

    def get_daily_progress(self, user_id: str, effective_date: date) -> DailyProgressRecord | None:
        return self._d.progress.get((user_id, effective_date))

    def save_daily_progress(self, record: DailyProgressRecord) -> None:
        key = (record.user_id, record.effective_date)
        existing = self._d.progress.get(key)
        if existing is not None:   # snapshot alanları ilk kayıttan kalır
            record = replace(record, daily_target_snapshot=existing.daily_target_snapshot,
                             streak_before=existing.streak_before)
        self._d.progress[key] = record

    def insert_book_completion(self, user_id: str, book_id: str, book_pages: int, awarded_xp: int) -> bool:
        key = (user_id, book_id)
        if key in self._d.completed_books:
            return False
        self._d.completed_books[key] = awarded_xp
        return True

    def add_streak_events(self, user_id: str, freeze_days: Sequence[date], reset_days: Sequence[date]) -> None:
        for day in freeze_days:
            self._d.streak_events.setdefault((user_id, day), "freeze")
        for day in reset_days:
            self._d.streak_events.setdefault((user_id, day), "break")

    def insert_event(self, event: ReadingEvent) -> None:
        self._d.events[(event.user_id, event.idempotency_key)] = event

    def save_user_state(self, record: UserGamificationRecord) -> None:
        self._d.states[record.user_id] = record

    def insert_quiz_completion(
        self, user_id: str, quiz_id: str, correct_answers: int, total_questions: int, awarded_xp: int,
    ) -> bool:
        key = (user_id, quiz_id)
        if key in self._d.completed_quizzes:
            return False
        self._d.completed_quizzes[key] = awarded_xp
        return True
