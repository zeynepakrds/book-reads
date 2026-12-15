"""
BookReads Gamification — Streak Motoru (saf Python, çatı/veritabanı bağımsız)

Simülatör ve backend aynı fonksiyonları kullanmalıdır (tek doğruluk kaynağı).

Kurallar:
  * Bir gün, o günkü TOPLAM sayfa >= MIN_PAGES_FOR_STREAK ise "nitelikli"dir.
  * Nitelikli gün            -> ARTTIR  (INCREASE): streak +1.
  * Nitelikli olmayan gün    -> streak == 0 ise KORU (KEEP): hiçbir şey olmaz,
                                streak > 0 ve freeze varsa DONDUR (FREEZE): 1 kredi
                                harcanır, streak korunur (artmaz),
                                streak > 0 ve freeze yoksa SIFIRLA (RESET): streak 0.
  * Her takvim haftasının Pazartesi günü freeze kredisi haftalık değere SETLENİR
    (birikmez).
  * Günler sırayla işlenir. Backend, kullanıcı döndüğünde `settle_until` ile
    kaçırılan günleri yeniden oynatır; bu, simülatörün her günü işlemesiyle
    birebir aynı sonucu verir.
  * "Gün", kullanıcının yerel saatine ve gece kuşu kuralına göre belirlenen
    `effective_date`'tir (bkz. `compute_effective_date`).

Sorumlu: Matematik Ekibi
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .constants import (
    FREEZE_CREDITS_PER_WEEK,
    MIN_PAGES_FOR_STREAK,
    NIGHT_OWL_CUTOFF_HOUR,
    STREAK_TIERS,
)

MONDAY = 0  # datetime.weekday() değeri


class StreakAction(Enum):
    """Bir günün streak üzerindeki etkisi."""

    INCREASE = "increase"  # Arttır: streak +1
    KEEP = "keep"          # Koru: değişiklik yok
    FREEZE = "freeze"      # Dondur: freeze harcandı, streak korundu
    RESET = "reset"        # Sıfırla: streak 0'a düştü


@dataclass(frozen=True)
class StreakState:
    """
    Kullanıcının streak durumu.

    `settled_through`: işlenmiş son gün (dahil); henüz hiç işlenmediyse None.
    """

    current_streak: int = 0
    longest_streak: int = 0
    freeze_credits: int = FREEZE_CREDITS_PER_WEEK
    settled_through: date | None = None


@dataclass(frozen=True)
class DayOutcome:
    """Tek bir günün işlenmesinin sonucu."""

    state: StreakState
    day: date
    qualified: bool
    freeze_used: bool
    streak_broken: bool
    action: StreakAction


@dataclass(frozen=True)
class StreakUpdate:
    """Bir okuma isteği sonrası streak durumunun özeti (API yanıtı için)."""

    state: StreakState
    today_action: StreakAction            # bugünün etkisi: INCREASE veya KEEP
    freeze_days: tuple[date, ...]         # geriye dönük işlenen günlerde freeze harcananlar
    reset_days: tuple[date, ...]          # geriye dönük işlenen günlerde serinin sıfırlandığı günler
    is_extended: bool                     # bu istek streak'i artırdı mı
    freeze_credits_available: int         # bugün için kullanılabilir freeze kredisi


# ─── Streak yüzdesi ───────────────────────────────────────────────
def streak_percent(streak: int) -> int:
    """
    Streak uzunluğuna göre taban XP üzerine eklenen yüzde bonusu.

    Args:
        streak: Streak uzunluğu (>= 0).

    Returns:
        0, 10, 15 veya 25.

    Raises:
        ValueError: streak negatifse.
    """
    if streak < 0:
        raise ValueError("Streak negatif olamaz.")
    for min_len, pct in STREAK_TIERS:
        if streak >= min_len:
            return pct
    return 0


# ─── Tek gün işleme ───────────────────────────────────────────────
def _classify(qualified: bool, freeze_used: bool, broken: bool) -> StreakAction:
    """Günün sonucunu bir StreakAction değerine çevirir."""
    if qualified:
        return StreakAction.INCREASE
    if freeze_used:
        return StreakAction.FREEZE
    if broken:
        return StreakAction.RESET
    return StreakAction.KEEP


def _validate_day_inputs(state: StreakState, day: date, freeze_per_week: int) -> None:
    """`process_day` girdilerini doğrular."""
    if freeze_per_week < 0:
        raise ValueError("Haftalık freeze kredisi negatif olamaz.")
    if state.settled_through is not None and day != state.settled_through + timedelta(days=1):
        raise ValueError("Günler sırayla işlenmelidir (settled_through + 1).")


def _apply_day_rule(
    streak: int,
    longest: int,
    credits: int,
    qualified: bool,
) -> tuple[int, int, int, bool, bool]:
    """Tek günün streak, freeze ve kırılma kuralını uygular."""
    if qualified:
        new_streak = streak + 1
        return new_streak, max(longest, new_streak), credits, False, False
    if streak > 0 and credits > 0:
        return streak, longest, credits - 1, True, False
    if streak > 0:
        return 0, longest, credits, False, True
    return streak, longest, credits, False, False


def process_day(
    state: StreakState,
    day: date,
    qualified: bool,
    freeze_per_week: int = FREEZE_CREDITS_PER_WEEK,
) -> DayOutcome:
    """
    Tek bir günü işler. Günler ardışık olmalıdır (settled_through + 1).

    Args:
        state: Günden önceki streak durumu.
        day: İşlenecek gün (effective_date).
        qualified: O günün toplam sayfası asgari eşiğe ulaştı mı?
        freeze_per_week: Her Pazartesi setlenen freeze kredisi (>= 0).

    Returns:
        DayOutcome: yeni durum, gün, bayraklar ve StreakAction.

    Raises:
        ValueError: freeze_per_week negatifse veya gün sırayla işlenmiyorsa.
    """
    _validate_day_inputs(state, day, freeze_per_week)
    credits = freeze_per_week if day.weekday() == MONDAY else state.freeze_credits
    streak, longest, credits, freeze_used, broken = _apply_day_rule(
        state.current_streak, state.longest_streak, credits, qualified,
    )
    new_state = StreakState(streak, longest, credits, day)
    return DayOutcome(
        new_state, day, qualified, freeze_used, broken,
        _classify(qualified, freeze_used, broken),
    )


def settle_until(
    state: StreakState,
    today: date,
    freeze_per_week: int = FREEZE_CREDITS_PER_WEEK,
) -> tuple[StreakState, list[DayOutcome]]:
    """
    `today`den ÖNCEKİ, işlenmemiş tüm günleri "nitelikli değil" olarak sırayla işler.
    Bugünün kendisi işlenmez (bugün henüz bitmedi). Hiç aktivite yoksa durum değişmez.

    Args:
        state: Mevcut durum.
        today: Bugünün effective_date'i.
        freeze_per_week: Haftalık freeze kredisi.

    Returns:
        (güncel durum, işlenen günlerin DayOutcome listesi).

    Raises:
        ValueError: today, settled_through'dan önceyse.
    """
    outcomes: list[DayOutcome] = []
    if state.settled_through is None:
        return state, outcomes
    if today < state.settled_through:
        raise ValueError("today, settled_through'dan önce olamaz.")
    day = state.settled_through + timedelta(days=1)
    while day < today:
        outcome = process_day(state, day, False, freeze_per_week)
        state = outcome.state
        outcomes.append(outcome)
        day += timedelta(days=1)
    return state, outcomes


def available_freeze_credits(
    state: StreakState,
    today: date,
    freeze_per_week: int = FREEZE_CREDITS_PER_WEEK,
) -> int:
    """
    Bugün için kullanılabilir freeze kredisini döner.

    `state`, bugünden önceki günlere kadar işlenmiş (settle_until sonrası) olmalıdır.
    Bugün Pazartesi ise ve bugün henüz işlenmediyse kredi, yeni haftanın değerine
    setlenmiş sayılır.

    Args:
        state: settle_until sonrası durum.
        today: Bugünün effective_date'i.
        freeze_per_week: Haftalık freeze kredisi.

    Returns:
        Kullanılabilir freeze kredisi.
    """
    if state.settled_through != today and today.weekday() == MONDAY:
        return freeze_per_week
    return state.freeze_credits


def update_streak(
    state: StreakState,
    today: date,
    pages_today_total: int,
    min_pages: int = MIN_PAGES_FOR_STREAK,
    freeze_per_week: int = FREEZE_CREDITS_PER_WEEK,
) -> StreakUpdate:
    """
    Bir okuma isteği geldiğinde streak durumunu günceller: önce kaçırılan günler
    işlenir (Dondur / Sıfırla), sonra bugün yeterli okunduysa streak arttırılır.

    Aynı gün birden fazla okumada streak yalnızca bir kez artar.

    Args:
        state: Veritabanındaki mevcut durum.
        today: Bugünün effective_date'i.
        pages_today_total: Bugün (bu istek dahil) okunan TOPLAM sayfa (>= 0).
        min_pages: Günün nitelikli sayılması için asgari sayfa.
        freeze_per_week: Haftalık freeze kredisi.

    Returns:
        StreakUpdate: yeni durum, bugünün etkisi, dondurulan/sıfırlanan günler.

    Raises:
        ValueError: pages_today_total negatifse veya today geçmişteyse.
    """
    if pages_today_total < 0:
        raise ValueError("Okunan sayfa sayısı negatif olamaz.")
    settled, outcomes = settle_until(state, today, freeze_per_week)
    freeze_days = tuple(o.day for o in outcomes if o.action is StreakAction.FREEZE)
    reset_days = tuple(o.day for o in outcomes if o.action is StreakAction.RESET)

    extended = pages_today_total >= min_pages and settled.settled_through != today
    if extended:
        settled = process_day(settled, today, True, freeze_per_week).state
    return StreakUpdate(
        state=settled,
        today_action=StreakAction.INCREASE if extended else StreakAction.KEEP,
        freeze_days=freeze_days,
        reset_days=reset_days,
        is_extended=extended,
        freeze_credits_available=available_freeze_credits(settled, today, freeze_per_week),
    )


# ─── Gün sınırı (gece kuşu + saat dilimi) ─────────────────────────
def compute_effective_date(
    now_utc: datetime,
    timezone_name: str,
    last_effective_date: date | None = None,
    cutoff_hour: int = NIGHT_OWL_CUTOFF_HOUR,
) -> date:
    """
    Sunucunun UTC zamanından, kullanıcının "streak günü"nü (effective_date) hesaplar.

    Kullanıcının yerel saati 00:00 ile `cutoff_hour` (varsayılan 03:00) arasındaysa
    okuma bir önceki güne yazılır (gece kuşu toleransı). Sonuç, kullanıcının son
    effective_date'inden geriye gitmez (saat dilimi değişikliğiyle gün kazanmayı önler).

    Args:
        now_utc: Saat dilimi bilgisi olan (aware) zaman; sunucu saatinden gelmelidir.
        timezone_name: IANA saat dilimi adı, örn. "Europe/Istanbul".
        last_effective_date: Kullanıcının daha önce kaydedilmiş son effective_date'i.
        cutoff_hour: Gece kuşu sınırı (0-23).

    Returns:
        effective_date.

    Raises:
        ValueError: now_utc saat dilimsizse, saat dilimi adı geçersizse veya
            cutoff_hour 0-23 aralığında değilse.
    """
    if now_utc.tzinfo is None:
        raise ValueError("now_utc saat dilimi bilgisi içermelidir (aware datetime).")
    if not 0 <= cutoff_hour <= 23:
        raise ValueError("cutoff_hour 0 ile 23 arasında olmalıdır.")
    try:
        local = now_utc.astimezone(ZoneInfo(timezone_name))
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise ValueError(f"Geçersiz saat dilimi: {timezone_name!r}") from exc
    effective = local.date()
    if local.hour < cutoff_hour:
        effective -= timedelta(days=1)
    if last_effective_date is not None and effective < last_effective_date:
        effective = last_effective_date
    return effective
