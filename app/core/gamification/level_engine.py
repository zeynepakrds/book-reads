"""
BookReads Gamification — Seviye Motoru (saf Python, çatı/veritabanı bağımsız)

Formüller:
    Threshold(L) = 100 * (L - 1)^2
    Level(XP)    = isqrt(XP // 100) + 1          (≡ floor(0,1 * sqrt(XP)) + 1)
    ΔXP(L)       = Threshold(L + 1) - Threshold(L) = 100 * (2L - 1)

Tüm hesaplar tam sayı aritmetiğiyle yapılır; kayan nokta yuvarlama hatası yoktur.

Sorumlu: Matematik Ekibi
"""
import math
from typing import NamedTuple

from .constants import LEVEL_XP_BASE

PERCENT_SCALE = 10_000  # yüzde x100: 2 ondalık basamak için tam sayı ölçeği


class LevelProgress(NamedTuple):
    """Bir toplam XP değerine karşılık gelen seviye durumu."""

    level: int                  # mevcut seviye (>= 1)
    next_level_threshold: int   # bir sonraki seviyeye ulaşmak için gereken toplam XP
    xp_to_next_level: int       # bir sonraki seviyeye kalan XP
    progress_pct: float         # seviye içi ilerleme yüzdesi, 2 ondalığa aşağı yuvarlı [0,00 - 99,99]


def level_threshold(level: int) -> int:
    """
    Verilen seviyeye ulaşmak için gereken kümülatif XP'yi döner.

    Args:
        level: Hedef seviye (>= 1).

    Returns:
        100 * (level - 1)^2

    Raises:
        ValueError: level 1'den küçükse.
    """
    if level < 1:
        raise ValueError("Seviye en az 1 olmalıdır.")
    return LEVEL_XP_BASE * (level - 1) ** 2


def marginal_level_cost(level: int) -> int:
    """
    `level` seviyesinden `level + 1` seviyesine geçmenin XP maliyetini döner.

    Args:
        level: Mevcut seviye (>= 1).

    Returns:
        100 * (2 * level - 1)

    Raises:
        ValueError: level 1'den küçükse.
    """
    if level < 1:
        raise ValueError("Seviye en az 1 olmalıdır.")
    return LEVEL_XP_BASE * (2 * level - 1)


def calculate_level(total_xp: int) -> LevelProgress:
    """
    Toplam XP'den mevcut seviyeyi, bir sonraki eşiği, kalan XP'yi ve seviye içi
    ilerleme yüzdesini hesaplar.

    Args:
        total_xp: Kullanıcının toplam XP'si (>= 0).

    Returns:
        LevelProgress(level, next_level_threshold, xp_to_next_level, progress_pct).
        Dört elemanlı demet gibi açılabilir: `level, nxt, needed, pct = calculate_level(xp)`.
        `progress_pct` 2 ondalığa AŞAĞI yuvarlanır; böylece %100 yalnızca seviye
        atlandığında (yeni seviyenin %0'ı olarak) görünür.

    Raises:
        ValueError: total_xp negatifse.
    """
    if total_xp < 0:
        raise ValueError("Toplam XP negatif olamaz.")
    level = math.isqrt(total_xp // LEVEL_XP_BASE) + 1
    base = level_threshold(level)
    nxt = level_threshold(level + 1)
    progress = (PERCENT_SCALE * (total_xp - base) // (nxt - base)) / 100
    return LevelProgress(level, nxt, nxt - total_xp, progress)


def levels_gained(xp_before: int, xp_after: int) -> int:
    """
    XP artışı sonucunda kaç seviye atlandığını döner (API'deki `leveled_up` için).

    Args:
        xp_before: Önceki toplam XP (>= 0).
        xp_after: Sonraki toplam XP (>= xp_before).

    Returns:
        Atlanan seviye sayısı (0 ise seviye atlanmadı).

    Raises:
        ValueError: XP değerleri negatifse veya xp_after < xp_before ise.
    """
    if xp_after < xp_before:
        raise ValueError("Sonraki XP, önceki XP'den küçük olamaz.")
    return calculate_level(xp_after).level - calculate_level(xp_before).level


def did_level_up(xp_before: int, xp_after: int) -> bool:
    """
    XP artışı en az bir seviye atlattı mı?

    Args:
        xp_before: Önceki toplam XP.
        xp_after: Sonraki toplam XP.

    Returns:
        En az bir seviye atlandıysa True.

    Raises:
        ValueError: `levels_gained` ile aynı koşullarda.
    """
    return levels_gained(xp_before, xp_after) > 0
