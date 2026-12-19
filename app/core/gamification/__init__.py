"""
BookReads Gamification — Saf Python Çekirdek Motoru

Web çatılarından (FastAPI) ve veritabanından bağımsızdır; yalnızca standart
kütüphaneyi kullanır. Backend bu paketi doğrudan çağırır:

    from app.core.gamification import calculate_reading_xp, update_streak, calculate_level

Modüller:
    config_loader    `config/gamification.yaml` yükleyici ve doğrulayıcı
    constants        konfigürasyondan yüklenen oyun ekonomisi sabitleri
    xp_engine        okuma / kitap / quiz XP hesapları
    streak_engine    streak, freeze ve gün sınırı (effective_date) kuralları
    level_engine     XP -> seviye, ilerleme yüzdesi, seviye atlama
    badge_evaluator  rozet (badge) kuralları ve ilerleme değerlendirmesi
    simulator        kullanıcı davranış simülatörü ve Monte Carlo analizi
"""
from .badge_evaluator import (
    BADGE_CATALOG,
    BadgeCategory,
    BadgeDefinition,
    BadgeEvaluation,
    BadgeMetrics,
    BadgeProgress,
    calculate_badge_progress,
    evaluate_badges,
    get_badge_by_code,
)
from .config_loader import (
    DEFAULT_CONFIG_PATH,
    GamificationConfig,
    load_gamification_config,
)
from .level_engine import (
    LevelProgress,
    calculate_level,
    did_level_up,
    level_threshold,
    levels_gained,
    marginal_level_cost,
)
from .streak_engine import (
    DayOutcome,
    StreakAction,
    StreakState,
    StreakUpdate,
    available_freeze_credits,
    compute_effective_date,
    process_day,
    settle_until,
    streak_percent,
    update_streak,
)
from .xp_engine import (
    ReadingXP,
    calculate_book_completion_xp,
    calculate_quiz_xp,
    calculate_reading_xp,
    cumulative_base_xp_x10,
    daily_base_xp,
    daily_streak_bonus,
    daily_target_bonus,
)

__all__ = [
    "BADGE_CATALOG",
    "BadgeCategory",
    "BadgeDefinition",
    "BadgeEvaluation",
    "BadgeMetrics",
    "BadgeProgress",
    "DEFAULT_CONFIG_PATH",
    "DayOutcome",
    "GamificationConfig",
    "LevelProgress",
    "ReadingXP",
    "StreakAction",
    "StreakState",
    "StreakUpdate",
    "available_freeze_credits",
    "calculate_badge_progress",
    "calculate_book_completion_xp",
    "calculate_level",
    "calculate_quiz_xp",
    "calculate_reading_xp",
    "compute_effective_date",
    "cumulative_base_xp_x10",
    "daily_base_xp",
    "daily_streak_bonus",
    "daily_target_bonus",
    "did_level_up",
    "evaluate_badges",
    "get_badge_by_code",
    "level_threshold",
    "levels_gained",
    "load_gamification_config",
    "marginal_level_cost",
    "process_day",
    "settle_until",
    "streak_percent",
    "update_streak",
]
