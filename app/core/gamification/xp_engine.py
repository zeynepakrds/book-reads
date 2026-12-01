"""
BookReads Gamification — XP Motoru (saf Python, çatı/veritabanı bağımsız)

Tasarım ilkeleri:
  1. Tüm hesaplar TAM SAYI aritmetiğiyle yapılır (float / banker's rounding yok).
  2. Günlük XP, günün TOPLAM sayfasının bir fonksiyonudur; oturumlar bu kümülatif
     fonksiyonun farkı olarak hesaplanır. Böylece kullanıcı sayfalarını kaç parçaya
     bölerse bölsün günlük toplam XP değişmez.
  3. Streak çarpanı yalnızca taban XP'ye uygulanır; günün yüzdesi, günün streak
     değerine (bugün nitelikli olduysa dahil) göre belirlenir.

Sorumlu: Matematik Ekibi
"""
from typing import TypedDict

from .constants import (
    BOOK_COMPLETION_PERCENT,
    DAILY_BASE_XP_CAP,
    MAX_BOOK_COMPLETION_XP,
    MIN_PAGES_FOR_STREAK,
    QUIZ_XP_PER_CORRECT,
    TARGET_BONUS_XP,
    XP_SCALE,
    XP_TIERS,
)
from .streak_engine import streak_percent

PERCENT_DIVISOR = 100


class ReadingXP(TypedDict):
    """`calculate_reading_xp` çıktısı (tüm XP değerleri tam sayı ve >= 0)."""

    raw_pages: int
    base_xp: int
    target_bonus_xp: int
    streak_multiplier_xp: int
    base_plus_target_xp: int
    reading_total_xp: int
    is_target_completed: bool


# ─── Günlük taban XP ──────────────────────────────────────────────
def cumulative_base_xp_x10(pages_today: int) -> int:
    """
    Günün toplam `pages_today` sayfası için kümülatif taban XP'nin 10 katını döner.

    Kademeler `constants.XP_TIERS` ile tanımlıdır (varsayılan: 1-100. sayfa 1,0 XP,
    101-250. sayfa 0,5 XP, 251+ sayfa 0,1 XP) ve sonuç günlük tavanla sınırlanır.

    Args:
        pages_today: Günün toplam sayfası (>= 0).

    Returns:
        Kümülatif taban XP × 10.

    Raises:
        ValueError: pages_today negatifse.
    """
    if pages_today < 0:
        raise ValueError("Okunan sayfa sayısı negatif olamaz.")
    total = 0
    tier_start = 0
    for tier_end, rate in XP_TIERS:
        if pages_today <= tier_start:
            break
        upper = pages_today if tier_end is None else min(pages_today, tier_end)
        total += (upper - tier_start) * rate
        if tier_end is None:
            break
        tier_start = tier_end
    return min(total, DAILY_BASE_XP_CAP * XP_SCALE)


def daily_base_xp(pages_today: int) -> int:
    """
    Günün toplam sayfasından elde edilen TAM SAYI taban XP (aşağı yuvarlanmış).

    Args:
        pages_today: Günün toplam sayfası (>= 0).

    Returns:
        Taban XP (0 ile günlük tavan arasında).

    Raises:
        ValueError: pages_today negatifse.
    """
    return cumulative_base_xp_x10(pages_today) // XP_SCALE


def daily_target_bonus(pages_today: int, daily_target: int) -> int:
    """
    Günlük hedef tamamlandıysa hedef bonusunu, değilse 0 döner.

    Args:
        pages_today: Günün toplam sayfası.
        daily_target: Kullanıcının günlük hedefi; 0 veya negatifse bonus devre dışıdır.

    Returns:
        TARGET_BONUS_XP veya 0.
    """
    if daily_target > 0 and pages_today >= daily_target:
        return TARGET_BONUS_XP
    return 0


def daily_streak_bonus(
    pages_today: int,
    streak_before: int,
    min_pages: int = MIN_PAGES_FOR_STREAK,
) -> int:
    """
    Günlük streak bonusu = taban_xp * yüzde // 100.

    Bugün nitelikli olursa (sayfa >= min_pages) günün streak değeri
    `streak_before + 1` sayılır ve yüzde buna göre seçilir.

    Args:
        pages_today: Günün toplam sayfası.
        streak_before: Bugünden ÖNCEKİ streak (>= 0).
        min_pages: Günün nitelikli sayılması için asgari sayfa.

    Returns:
        Streak bonusu (tam sayı).

    Raises:
        ValueError: streak_before veya pages_today negatifse.
    """
    if streak_before < 0:
        raise ValueError("Streak negatif olamaz.")
    streak_today = streak_before + (1 if pages_today >= min_pages else 0)
    return daily_base_xp(pages_today) * streak_percent(streak_today) // PERCENT_DIVISOR


def calculate_reading_xp(
    pages_read: int,
    daily_target: int = 0,
    already_read_today: int = 0,
    streak_before: int = 0,
    min_pages: int = MIN_PAGES_FOR_STREAK,
) -> ReadingXP:
    """
    Bir okuma OTURUMUNDAN kazanılan XP'yi hesaplar.

    Oturum payı, günlük kümülatif XP fonksiyonunun farkıdır:
    X(already + pages) - X(already). Bu yüzden günlük toplam, sayfaların kaç
    oturuma bölündüğünden bağımsızdır.

    Args:
        pages_read: Bu oturumda okunan sayfa (>= 0).
        daily_target: Sunucuda kayıtlı günlük hedef; 0 ise bonus yok.
        already_read_today: Bugün bu oturumdan önce okunan toplam sayfa (>= 0).
        streak_before: Bugünden önceki streak (günün ilk isteğinde sabitlenir).
        min_pages: Streak için asgari günlük sayfa.

    Returns:
        ReadingXP sözlüğü (base_xp, target_bonus_xp, streak_multiplier_xp,
        base_plus_target_xp, reading_total_xp, is_target_completed, raw_pages).

    Raises:
        ValueError: Sayfa veya streak değerleri negatifse.
    """
    if pages_read < 0:
        raise ValueError("Okunan sayfa sayısı negatif olamaz.")
    if already_read_today < 0:
        raise ValueError("Bugün daha önce okunan sayfa negatif olamaz.")

    before = already_read_today
    after = already_read_today + pages_read

    base = daily_base_xp(after) - daily_base_xp(before)
    target = daily_target_bonus(after, daily_target) - daily_target_bonus(before, daily_target)
    streak = (
        daily_streak_bonus(after, streak_before, min_pages)
        - daily_streak_bonus(before, streak_before, min_pages)
    )
    return {
        "raw_pages": pages_read,
        "base_xp": base,
        "target_bonus_xp": target,
        "streak_multiplier_xp": streak,
        "base_plus_target_xp": base + target,
        "reading_total_xp": base + target + streak,
        "is_target_completed": target > 0,
    }


# ─── Kitap ve quiz ────────────────────────────────────────────────
def calculate_book_completion_xp(
    book_total_pages: int,
    max_bonus: int = MAX_BOOK_COMPLETION_XP,
) -> int:
    """
    Kitap bitirme bonusu: sayfa sayısının %20'si (tam sayı bölmesi), en fazla `max_bonus`.

    Args:
        book_total_pages: Kitabın toplam sayfası (> 0); sunucu kataloğundan gelmelidir.
        max_bonus: Kitap başına tavan XP.

    Returns:
        Bitirme bonusu.

    Raises:
        ValueError: Sayfa sayısı pozitif değilse.
    """
    if book_total_pages <= 0:
        raise ValueError("Kitap sayfa sayısı pozitif olmalıdır.")
    return min(book_total_pages * BOOK_COMPLETION_PERCENT // PERCENT_DIVISOR, max_bonus)


def calculate_quiz_xp(correct_answers: int, total_questions: int) -> int:
    """
    Quiz XP'si: doğru cevap başına sabit XP.

    Args:
        correct_answers: Doğru cevap sayısı (>= 0).
        total_questions: Toplam soru sayısı (>= correct_answers).

    Returns:
        Quiz XP'si.

    Raises:
        ValueError: Sayılar negatifse veya doğru sayısı toplamı aşıyorsa.
    """
    if total_questions < 0 or correct_answers < 0:
        raise ValueError("Soru sayıları negatif olamaz.")
    if correct_answers > total_questions:
        raise ValueError("Doğru sayısı toplam soru sayısını aşamaz.")
    return correct_answers * QUIZ_XP_PER_CORRECT
