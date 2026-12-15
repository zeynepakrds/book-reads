"""
BookReads Gamification — Rozet (Badge) Değerlendirme Motoru (saf Python)

Kullanıcının birikimli okuma metriklerine (tamamlanan kitap, streak, toplam sayfa,
seviye) göre hak edilen rozetleri deterministik ve idempotent biçimde değerlendirir.

Tasarım ilkeleri:
  1. Saf Python: yalnızca standart kütüphaneyi kullanır (çatı/veritabanı bağımsız).
  2. İdempotent: daha önce kazanılan rozetler (`already_earned`) bir daha
     `newly_earned` listesinde dönmez; ancak kazanılmış olarak korunur (geri alınmaz).
  3. Tam sayı aritmetiği: ilerleme yüzdeleri 2 ondalığa aşağı yuvarlanır;
     %100 yalnızca eşik gerçekten karşılandığında veya rozet daha önce kazanıldığında
     görünür.

Sorumlu: Matematik Ekibi
"""
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

from .constants import (
    BADGE_BOOK_COLLECTOR_BOOKS,
    BADGE_BOOKWORM_PAGES,
    BADGE_FIRST_STEP_BOOKS,
    BADGE_LITERARY_SAGE_LEVEL,
    BADGE_MARATHON_READER_PAGES,
    BADGE_ON_FIRE_STREAK,
    BADGE_RISING_STAR_LEVEL,
    BADGE_STREAK_MASTER_STREAK,
)

PERCENT_SCALE = 10_000  # yüzde x100: 2 ondalık basamak için tam sayı ölçeği


class BadgeCategory(str, Enum):
    """Rozetin hangi oyunlaştırma boyutuna ait olduğunu belirtir."""

    BOOK = "book"
    STREAK = "streak"
    PAGES = "pages"
    LEVEL = "level"


@dataclass(frozen=True)
class BadgeDefinition:
    """Tek bir rozetin kural ve meta tanımı."""

    code: str
    title: str
    description: str
    category: BadgeCategory
    threshold: int

    def __post_init__(self) -> None:
        if not self.code or not self.code.strip():
            raise ValueError("Rozet kodu boş olamaz.")
        if self.threshold <= 0:
            raise ValueError("Rozet eşiği pozitif olmalıdır.")


@dataclass(frozen=True)
class BadgeMetrics:
    """Rozet değerlendirmesine giren birikimli kullanıcı metrikleri."""

    books_completed: int = 0
    current_streak: int = 0
    longest_streak: int = 0
    total_pages_read: int = 0
    current_level: int = 1

    def __post_init__(self) -> None:
        if self.books_completed < 0:
            raise ValueError("Tamamlanan kitap sayısı negatif olamaz.")
        if self.current_streak < 0 or self.longest_streak < 0:
            raise ValueError("Streak değerleri negatif olamaz.")
        if self.total_pages_read < 0:
            raise ValueError("Toplam okunan sayfa sayısı negatif olamaz.")
        if self.current_level < 1:
            raise ValueError("Seviye en az 1 olmalıdır.")

    @property
    def best_streak(self) -> int:
        """Mevcut ve en uzun streak değerlerinin büyüğünü döner."""
        return max(self.current_streak, self.longest_streak)


@dataclass(frozen=True)
class BadgeProgress:
    """Tek bir rozet için mevcut ilerleme ve kazanılma durumu."""

    badge: BadgeDefinition
    current_value: int
    target_value: int
    progress_pct: float
    earned: bool


@dataclass(frozen=True)
class BadgeEvaluation:
    """`evaluate_badges` çağrısının toplu sonucu."""

    newly_earned: tuple[BadgeDefinition, ...]
    all_earned_codes: frozenset[str]
    progress: tuple[BadgeProgress, ...]


BADGE_CATALOG: tuple[BadgeDefinition, ...] = (
    BadgeDefinition(
        code="first_step",
        title="İlk Adım",
        description="İlk kitabını tamamla.",
        category=BadgeCategory.BOOK,
        threshold=BADGE_FIRST_STEP_BOOKS,
    ),
    BadgeDefinition(
        code="book_collector",
        title="Kitap Koleksiyoncusu",
        description="Toplam 5 kitap tamamla.",
        category=BadgeCategory.BOOK,
        threshold=BADGE_BOOK_COLLECTOR_BOOKS,
    ),
    BadgeDefinition(
        code="on_fire",
        title="Alev Aldı",
        description="7 günlük kesintisiz okuma serisine ulaş.",
        category=BadgeCategory.STREAK,
        threshold=BADGE_ON_FIRE_STREAK,
    ),
    BadgeDefinition(
        code="streak_master",
        title="Seri Ustası",
        description="30 günlük kesintisiz okuma serisine ulaş.",
        category=BadgeCategory.STREAK,
        threshold=BADGE_STREAK_MASTER_STREAK,
    ),
    BadgeDefinition(
        code="bookworm",
        title="Kitap Kurdu",
        description="Toplam 1.000 sayfa oku.",
        category=BadgeCategory.PAGES,
        threshold=BADGE_BOOKWORM_PAGES,
    ),
    BadgeDefinition(
        code="marathon_reader",
        title="Maraton Okuru",
        description="Toplam 5.000 sayfa oku.",
        category=BadgeCategory.PAGES,
        threshold=BADGE_MARATHON_READER_PAGES,
    ),
    BadgeDefinition(
        code="rising_star",
        title="Yükselen Yıldız",
        description="Seviye 5'e ulaş.",
        category=BadgeCategory.LEVEL,
        threshold=BADGE_RISING_STAR_LEVEL,
    ),
    BadgeDefinition(
        code="literary_sage",
        title="Bilge Okur",
        description="Seviye 10'a ulaş.",
        category=BadgeCategory.LEVEL,
        threshold=BADGE_LITERARY_SAGE_LEVEL,
    ),
)


def _metric_value_for(category: BadgeCategory, metrics: BadgeMetrics) -> int:
    """Verilen rozet kategorisinin karşılık geldiği kullanıcı metriğini döner."""
    mapping = {
        BadgeCategory.BOOK: metrics.books_completed,
        BadgeCategory.STREAK: metrics.best_streak,
        BadgeCategory.PAGES: metrics.total_pages_read,
        BadgeCategory.LEVEL: metrics.current_level,
    }
    return mapping[category]


def _normalize_earned_codes(already_earned: Iterable[str]) -> frozenset[str]:
    """Daha önce kazanılmış rozet kodlarını doğrular ve kümeye çevirir."""
    codes: set[str] = set()
    for code in already_earned:
        if not isinstance(code, str) or not code.strip():
            raise ValueError("Kazanılmış rozet kodu boş olamaz.")
        codes.add(code.strip())
    return frozenset(codes)


def get_badge_by_code(
    code: str,
    catalog: Sequence[BadgeDefinition] = BADGE_CATALOG,
) -> BadgeDefinition | None:
    """
    Rozet koduna göre katalogdan tanımı döner; bulunamazsa None döner.

    Args:
        code: Aranacak rozet kodu (ör. "first_step").
        catalog: Arama yapılacak rozet kataloğu.

    Returns:
        Eşleşen BadgeDefinition veya None.
    """
    for badge in catalog:
        if badge.code == code:
            return badge
    return None


def calculate_badge_progress(
    badge: BadgeDefinition,
    metrics: BadgeMetrics,
    already_earned: bool = False,
) -> BadgeProgress:
    """
    Tek bir rozet için ilerleme yüzdesini ve kazanılma durumunu hesaplar.

    Args:
        badge: Değerlendirilecek rozet tanımı.
        metrics: Kullanıcının birikimli metrikleri.
        already_earned: Rozet daha önce kazanıldıysa True (geri alınmaz).

    Returns:
        BadgeProgress: güncel değer, hedef eşik, yüzde [0.0, 100.0] ve earned.
    """
    current = _metric_value_for(badge.category, metrics)
    earned = already_earned or current >= badge.threshold
    progress_pct = 100.0 if earned else (PERCENT_SCALE * current // badge.threshold) / 100
    return BadgeProgress(
        badge=badge,
        current_value=current,
        target_value=badge.threshold,
        progress_pct=progress_pct,
        earned=earned,
    )


def evaluate_badges(
    metrics: BadgeMetrics,
    already_earned: Iterable[str] = (),
    catalog: Sequence[BadgeDefinition] = BADGE_CATALOG,
) -> BadgeEvaluation:
    """
    Kullanıcı metriklerine göre yeni açılan rozetleri ve katalog ilerlemesini hesaplar.

    Daha önce kazanılmış rozetler `newly_earned` içinde tekrarlanmaz ve mevcut metrik
    düşse bile (ör. streak sıfırlansa bile) kazanılmış olarak kalır.

    Args:
        metrics: Kullanıcının güncel birikimli metrikleri.
        already_earned: Kullanıcının daha önce kazandığı rozet kodları.
        catalog: Değerlendirilecek rozet kataloğu (varsayılan: BADGE_CATALOG).

    Returns:
        BadgeEvaluation: yeni kazanılanlar, tüm kazanılmış kodlar ve ilerleme listesi.

    Raises:
        ValueError: already_earned içinde boş/geçersiz kod veya katalogda yinelenen kod varsa.
    """
    earned_before = _normalize_earned_codes(already_earned)
    seen_codes: set[str] = set()
    newly_earned: list[BadgeDefinition] = []
    progress_items: list[BadgeProgress] = []
    all_earned: set[str] = set(earned_before)

    for badge in catalog:
        if badge.code in seen_codes:
            raise ValueError(f"Katalogda yinelenen rozet kodu: {badge.code!r}")
        seen_codes.add(badge.code)

        was_earned = badge.code in earned_before
        item = calculate_badge_progress(badge, metrics, already_earned=was_earned)
        progress_items.append(item)
        if item.earned and not was_earned:
            newly_earned.append(badge)
            all_earned.add(badge.code)

    return BadgeEvaluation(
        newly_earned=tuple(newly_earned),
        all_earned_codes=frozenset(all_earned),
        progress=tuple(progress_items),
    )
