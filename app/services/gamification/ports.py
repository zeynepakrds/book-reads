"""
BookReads Gamification — Repository Arayüzü (port)

Servis katmanı veritabanını yalnızca bu arayüz üzerinden tanır. Adaptörler:
  * `MemoryGamificationRepository`  testler ve yerel deneme için
  * `SqlGamificationRepository`     PostgreSQL (üretim) / SQLite (test) için
"""
from collections.abc import Sequence
from contextlib import AbstractContextManager
from datetime import date
from typing import Protocol

from .models import (
    BookRecord,
    DailyProgressRecord,
    ReadingEvent,
    UserGamificationRecord,
)


class GamificationTransaction(Protocol):
    """Tek bir atomik işlem içinde kullanılan veri erişim işlemleri."""

    def lock_user_state(self, user_id: str) -> UserGamificationRecord:
        """Kullanıcının satırını oluşturup (yoksa) kilitler. Kullanıcı yoksa UserNotFoundError."""

    def find_event(self, user_id: str, idempotency_key: str) -> ReadingEvent | None:
        """Aynı Idempotency-Key ile daha önce işlenmiş isteği döner."""

    def get_book(self, book_id: str) -> BookRecord | None:
        """Kitap kataloğundan sayfa sayısını okur."""

    def is_book_completed(self, user_id: str, book_id: str) -> bool:
        """Kullanıcı bu kitabı daha önce bitirdi mi?"""

    def sum_book_pages(self, user_id: str, book_id: str) -> int:
        """Kullanıcının bu kitap için kaydettiği toplam sayfa."""

    def get_last_effective_date(self, user_id: str) -> date | None:
        """Kullanıcının günlük ilerleme kaydı olan son etkin tarihi."""

    def get_daily_progress(self, user_id: str, effective_date: date) -> DailyProgressRecord | None:
        """Bir günün ilerleme satırı (yoksa None)."""

    def save_daily_progress(self, record: DailyProgressRecord) -> None:
        """Günlük ilerleme satırını ekler veya günceller (snapshot alanları ilk kayıttan kalır)."""

    def insert_book_completion(self, user_id: str, book_id: str, book_pages: int, awarded_xp: int) -> bool:
        """Kitap bitirme kaydı ekler; satır gerçekten eklendiyse True (daha önce varsa False)."""

    def add_streak_events(self, user_id: str, freeze_days: Sequence[date], reset_days: Sequence[date]) -> None:
        """Freeze ('freeze') ve sıfırlanma ('break') günlerini kaydeder."""

    def insert_event(self, event: ReadingEvent) -> None:
        """Okuma olayını (XP dökümü ve yanıt özeti) kaydeder."""

    def save_user_state(self, record: UserGamificationRecord) -> None:
        """Kullanıcının XP, seviye ve streak alanlarını günceller."""


class GamificationRepository(Protocol):
    """Atomik işlem başlatan depo. `with repo.transaction() as tx:` bloğu başarıyla biterse
    commit, hata fırlatılırsa rollback yapılır."""

    def transaction(self) -> AbstractContextManager[GamificationTransaction]:
        """Yeni bir atomik işlem başlatır."""
