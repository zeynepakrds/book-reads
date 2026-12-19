"""
BookReads Gamification — Oyun Ekonomisi Sabitleri

Tüm parametreler `config/gamification.yaml` dosyasından `config_loader` aracılığıyla
yüklenir; hardcoded ("sihirli") sayı bırakılmaz. Mevcut tüm sabit adları geriye
uyumlu biçimde korunur.

Sorumlu: Matematik Ekibi
"""
from typing import Final

from .config_loader import GamificationConfig, load_gamification_config

CONFIG: Final[GamificationConfig] = load_gamification_config()

# ─── XP: günlük taban XP kademeleri (azalan getiri / soft cap) ─────
XP_SCALE: Final[int] = CONFIG.xp_scale
XP_TIERS: Final[tuple[tuple[int | None, int], ...]] = CONFIG.xp_tiers
DAILY_BASE_XP_CAP: Final[int] = CONFIG.daily_base_xp_cap
TARGET_BONUS_XP: Final[int] = CONFIG.target_bonus_xp

# ─── XP: kitap ve quiz ─────────────────────────────────────────────
BOOK_COMPLETION_PERCENT: Final[int] = CONFIG.book_completion_percent
MAX_BOOK_COMPLETION_XP: Final[int] = CONFIG.max_book_completion_xp
QUIZ_XP_PER_CORRECT: Final[int] = CONFIG.quiz_xp_per_correct

# ─── Streak ve freeze ──────────────────────────────────────────────
MIN_PAGES_FOR_STREAK: Final[int] = CONFIG.min_pages_for_streak
STREAK_TIERS: Final[tuple[tuple[int, int], ...]] = CONFIG.streak_tiers
FREEZE_CREDITS_PER_WEEK: Final[int] = CONFIG.freeze_credits_per_week
NIGHT_OWL_CUTOFF_HOUR: Final[int] = CONFIG.night_owl_cutoff_hour

# ─── Seviye ────────────────────────────────────────────────────────
LEVEL_XP_BASE: Final[int] = CONFIG.level_xp_base

# ─── Rozet (Badge) eşikleri ────────────────────────────────────────
BADGE_FIRST_STEP_BOOKS: Final[int] = CONFIG.badge_first_step_books
BADGE_BOOK_COLLECTOR_BOOKS: Final[int] = CONFIG.badge_book_collector_books
BADGE_ON_FIRE_STREAK: Final[int] = CONFIG.badge_on_fire_streak
BADGE_STREAK_MASTER_STREAK: Final[int] = CONFIG.badge_streak_master_streak
BADGE_BOOKWORM_PAGES: Final[int] = CONFIG.badge_bookworm_pages
BADGE_MARATHON_READER_PAGES: Final[int] = CONFIG.badge_marathon_reader_pages
BADGE_RISING_STAR_LEVEL: Final[int] = CONFIG.badge_rising_star_level
BADGE_LITERARY_SAGE_LEVEL: Final[int] = CONFIG.badge_literary_sage_level

# ─── Kullanıcı varsayılanları ve API sınırları ─────────────────────
DEFAULT_TIMEZONE: Final[str] = CONFIG.default_timezone
DEFAULT_DAILY_TARGET_PAGES: Final[int] = CONFIG.default_daily_target_pages
MAX_PAGES_PER_REQUEST: Final[int] = CONFIG.max_pages_per_request
