"""
BookReads Gamification — Servis Katmanı Veri Modelleri (saf Python, çatı bağımsız)

Tarihler `datetime.date`, tüm kimlikler (UUID) küçük harfli metin olarak taşınır.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from app.core.gamification.constants import DEFAULT_DAILY_TARGET_PAGES, DEFAULT_TIMEZONE


@dataclass(frozen=True)
class ReadingLogCommand:
    """Bir okuma kaydı isteği (HTTP katmanı bunu doğrulanmış alanlardan üretir)."""

    user_id: str
    book_id: str
    pages_read: int
    idempotency_key: str
    reading_log_id: str | None = None   # backend kendi reading_logs satırını açtıysa kimliği


@dataclass(frozen=True)
class UserGamificationRecord:
    """`user_gamification` tablosundaki bir satır."""

    user_id: str
    timezone: str = DEFAULT_TIMEZONE
    daily_target_pages: int = DEFAULT_DAILY_TARGET_PAGES
    total_xp: int = 0
    current_level: int = 1
    xp_to_next_level: int = 100
    level_progress_pct: float = 0.0
    current_streak: int = 0
    longest_streak: int = 0
    freeze_credits: int = 1
    streak_settled_through: date | None = None


@dataclass(frozen=True)
class DailyProgressRecord:
    """`user_daily_progress` tablosundaki bir satır (kullanıcı × gün)."""

    user_id: str
    effective_date: date
    daily_target_snapshot: int
    streak_before: int
    pages_total: int = 0
    qualified: bool = False


@dataclass(frozen=True)
class BookRecord:
    """Kitap kataloğundan yalnızca gereken bilgi."""

    book_id: str
    pages: int


@dataclass(frozen=True)
class ReadingEvent:
    """`gamification_reading_events` satırı: bir okuma isteğinin XP dökümü ve ilk yanıtı."""

    id: str
    user_id: str
    book_id: str
    idempotency_key: str
    effective_date: date
    pages_read: int
    base_xp: int
    target_bonus_xp: int
    streak_multiplier_xp: int
    book_completion_xp: int
    total_earned_xp: int
    is_streak_extended: bool
    response: dict[str, Any] = field(default_factory=dict)
    reading_log_id: str | None = None


@dataclass(frozen=True)
class ReadingOutcome:
    """Servisin döndürdüğü sonuç: API gövdesi ve yanıtın bir tekrar (replay) olup olmadığı."""

    body: dict[str, Any]
    replayed: bool = False


@dataclass(frozen=True)
class UserSnapshot:
    """Okuma uçları için bir kullanıcının saklanan oyunlaştırma verisi (kilitsiz okunur)."""

    state: UserGamificationRecord
    last_effective_date: date | None = None
    books_completed: int = 0
    total_pages_read: int = 0
    quizzes_completed: int = 0


@dataclass(frozen=True)
class LeaderboardRow:
    """Sıralama sorgusunun ham satırı (seri henüz bugüne göre işlenmemiştir)."""

    user_id: str
    username: str
    display_name: str
    avatar_color: str
    avatar_icon: str
    total_xp: int
    weekly_xp: int
    state: UserGamificationRecord
    #: Son okuma günü (``user_daily_progress``); profil "bugün"ü bununla hesaplar.
    last_effective_date: date | None = None


@dataclass(frozen=True)
class QuizResult:
    """Bitmiş bir quiz turunun oyunlaştırma sonucu."""

    awarded_xp: int
    total_xp: int
    current_level: int
    leveled_up: bool
    recorded: bool   # False: bu tur daha önce kaydedilmişti (XP ikinci kez verilmedi)
