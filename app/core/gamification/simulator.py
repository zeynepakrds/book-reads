"""
BookReads Gamification — Kullanıcı Simülatörü ve Monte Carlo Motoru

Farklı okuma personalarını gün gün simüle ederek XP, seviye, kitap ve streak
sonuçlarını raporlar. Streak/freeze kuralları `streak_engine.py`, XP kuralları
`xp_engine.py`, seviye kuralları `level_engine.py` modülündedir; simülatör yalnızca
davranışı (rastgele okuma) üretir.

Komut satırı:
    python3 -m app.core.gamification.simulator --all
    python3 -m app.core.gamification.simulator --all --markdown
    python3 -m app.core.gamification.simulator --days 60 --runs 500 --seed 7
    python3 -m app.core.gamification.simulator --all --min-pages 5

Sorumlu: Matematik Ekibi
"""
import argparse
import random
import statistics
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta

from .constants import FREEZE_CREDITS_PER_WEEK, MIN_PAGES_FOR_STREAK
from .level_engine import calculate_level
from .streak_engine import StreakState, process_day
from .xp_engine import (
    calculate_book_completion_xp,
    calculate_quiz_xp,
    calculate_reading_xp,
)


# ─── Veri Modelleri ───────────────────────────────────────────────
@dataclass
class ReadingPersona:
    """Bir kullanıcı arketipinin günlük okuma davranışını tanımlar."""

    name: str
    daily_pages_mean: float       # okunan günlerde ortalama sayfa
    daily_pages_std: float        # standart sapma
    daily_target: int             # kullanıcının günlük hedefi
    skip_probability: float       # günü tamamen atlama olasılığı
    avg_book_pages: int           # ortalama kitap uzunluğu
    quiz_accuracy: float          # her sorunun doğru olma olasılığı
    quiz_questions_per_book: int  # kitap başına quiz sorusu


CASUAL_READER = ReadingPersona(
    name="Az Okuyan (Casual)",
    daily_pages_mean=10.0, daily_pages_std=5.0, daily_target=10,
    skip_probability=0.30, avg_book_pages=200,
    quiz_accuracy=0.60, quiz_questions_per_book=5,
)
REGULAR_READER = ReadingPersona(
    name="Düzenli Okur (Regular)",
    daily_pages_mean=25.0, daily_pages_std=8.0, daily_target=20,
    skip_probability=0.10, avg_book_pages=280,
    quiz_accuracy=0.70, quiz_questions_per_book=5,
)
HARDCORE_READER = ReadingPersona(
    name="Kitap Kurdu (Hardcore)",
    daily_pages_mean=55.0, daily_pages_std=15.0, daily_target=40,
    skip_probability=0.03, avg_book_pages=350,
    quiz_accuracy=0.85, quiz_questions_per_book=10,
)
ALL_PERSONAS = [CASUAL_READER, REGULAR_READER, HARDCORE_READER]


@dataclass
class DayLog:
    """Simülasyonun tek bir gününe ait kayıt (kümülatif alanlar o güne kadardır)."""

    day: int
    date: date
    pages_read: int
    qualified: bool
    base_xp: int
    target_bonus: int
    streak_multiplier_xp: int
    book_completion_xp: int
    quiz_xp: int
    total_day_xp: int
    cumulative_xp: int
    level: int
    streak: int
    longest_streak: int
    freeze_used: bool
    streak_broken: bool
    cumulative_pages: int
    cumulative_books: int
    cumulative_freezes: int
    cumulative_breaks: int
    cumulative_days_read: int
    cumulative_qualified_days: int


@dataclass
class SimulationResult:
    """Bir simülasyon koşusunun özeti."""

    persona_name: str
    total_days: int
    total_pages_read: int
    total_xp_earned: int
    final_level: int
    final_streak: int
    longest_streak: int
    books_completed: int
    freeze_uses: int
    streak_breaks: int
    days_read: int
    days_skipped: int
    daily_logs: list[DayLog] = field(default_factory=list)


# ─── Tekil Simülatör Yardımcıları ─────────────────────────────────
def _sample_pages_today(persona: ReadingPersona, rng: random.Random) -> int:
    """Bir gün için okunan sayfa sayısını örnekler (atlanan günde 0 döner)."""
    if rng.random() < persona.skip_probability:
        return 0
    sampled = rng.gauss(persona.daily_pages_mean, persona.daily_pages_std)
    return max(1, int(round(sampled)))


def _settle_books_and_quizzes(
    book_pool: int,
    pages_today: int,
    persona: ReadingPersona,
    rng: random.Random,
) -> tuple[int, int, int, int]:
    """Sayfa havuzundan biten kitapları ve binomial quiz XP'lerini hesaplar."""
    if pages_today <= 0 or persona.avg_book_pages <= 0:
        return book_pool, 0, 0, 0

    pool = book_pool + pages_today
    completed = 0
    book_xp = 0
    quiz_xp = 0
    while pool >= persona.avg_book_pages:
        completed += 1
        pool -= persona.avg_book_pages
        book_xp += calculate_book_completion_xp(persona.avg_book_pages)
        correct = sum(
            1 for _ in range(persona.quiz_questions_per_book)
            if rng.random() < persona.quiz_accuracy
        )
        quiz_xp += calculate_quiz_xp(correct, persona.quiz_questions_per_book)
    return pool, completed, book_xp, quiz_xp


@dataclass
class _SimAccumulator:
    """Gün gün ilerleyen simülasyon sayaçlarını tek yerde tutar."""

    state: StreakState
    cumulative_xp: int = 0
    total_pages: int = 0
    books_completed: int = 0
    freeze_uses: int = 0
    streak_breaks: int = 0
    days_read: int = 0
    days_skipped: int = 0
    qualified_days: int = 0
    book_pool: int = 0


def _simulate_single_day(
    acc: _SimAccumulator,
    day_num: int,
    current_date: date,
    persona: ReadingPersona,
    rng: random.Random,
    freeze_credits_per_week: int,
    min_pages_for_streak: int,
) -> DayLog:
    """Tek bir günü simüle eder, biriktiriciyi günceller ve DayLog döner."""
    pages_today = _sample_pages_today(persona, rng)
    if pages_today == 0:
        acc.days_skipped += 1
    else:
        acc.days_read += 1
        acc.total_pages += pages_today

    xp = calculate_reading_xp(
        pages_read=pages_today,
        daily_target=persona.daily_target,
        already_read_today=0,
        streak_before=acc.state.current_streak,
        min_pages=min_pages_for_streak,
    )

    qualified = pages_today >= min_pages_for_streak
    outcome = process_day(acc.state, current_date, qualified, freeze_credits_per_week)
    acc.state = outcome.state
    acc.qualified_days += int(qualified)
    acc.freeze_uses += int(outcome.freeze_used)
    acc.streak_breaks += int(outcome.streak_broken)

    acc.book_pool, finished, book_xp, quiz_xp = _settle_books_and_quizzes(
        acc.book_pool, pages_today, persona, rng,
    )
    acc.books_completed += finished

    total_day_xp = xp["reading_total_xp"] + book_xp + quiz_xp
    acc.cumulative_xp += total_day_xp
    level = calculate_level(acc.cumulative_xp).level

    return DayLog(
        day=day_num, date=current_date, pages_read=pages_today, qualified=qualified,
        base_xp=xp["base_xp"], target_bonus=xp["target_bonus_xp"],
        streak_multiplier_xp=xp["streak_multiplier_xp"],
        book_completion_xp=book_xp, quiz_xp=quiz_xp,
        total_day_xp=total_day_xp, cumulative_xp=acc.cumulative_xp, level=level,
        streak=acc.state.current_streak, longest_streak=acc.state.longest_streak,
        freeze_used=outcome.freeze_used, streak_broken=outcome.streak_broken,
        cumulative_pages=acc.total_pages, cumulative_books=acc.books_completed,
        cumulative_freezes=acc.freeze_uses, cumulative_breaks=acc.streak_breaks,
        cumulative_days_read=acc.days_read,
        cumulative_qualified_days=acc.qualified_days,
    )


# ─── Tekil Simülatör ──────────────────────────────────────────────
def simulate_user(
    persona: ReadingPersona,
    days: int = 30,
    start_date: date | None = None,
    seed: int | None = None,
    freeze_credits_per_week: int = FREEZE_CREDITS_PER_WEEK,
    min_pages_for_streak: int = MIN_PAGES_FOR_STREAK,
    rng: random.Random | None = None,
) -> SimulationResult:
    """Verilen personanın okuma davranışını gün gün simüle eder (global RNG'ye dokunmaz)."""
    if days <= 0:
        raise ValueError("Simülasyon süresi en az 1 gün olmalıdır.")
    active_rng = rng if rng is not None else random.Random(seed)
    first_day = start_date if start_date is not None else date(2026, 1, 1)

    acc = _SimAccumulator(state=StreakState(freeze_credits=freeze_credits_per_week))
    logs = [
        _simulate_single_day(
            acc, day_num, first_day + timedelta(days=day_num - 1),
            persona, active_rng, freeze_credits_per_week, min_pages_for_streak,
        )
        for day_num in range(1, days + 1)
    ]

    return SimulationResult(
        persona_name=persona.name, total_days=days, total_pages_read=acc.total_pages,
        total_xp_earned=acc.cumulative_xp, final_level=logs[-1].level,
        final_streak=acc.state.current_streak, longest_streak=acc.state.longest_streak,
        books_completed=acc.books_completed, freeze_uses=acc.freeze_uses,
        streak_breaks=acc.streak_breaks, days_read=acc.days_read,
        days_skipped=acc.days_skipped, daily_logs=logs,
    )


METRIC_NAMES = (
    "pages", "xp", "level", "longest_streak",
    "freeze_uses", "books", "streak_breaks", "qualified_days",
)


def metrics_at(result: SimulationResult, day: int) -> dict[str, int]:
    """Bir koşunun `day`. günün sonundaki metrikleri (ön ek tutarlılığı sağlar)."""
    if not 1 <= day <= result.total_days:
        raise ValueError("day, simülasyon süresi içinde olmalıdır.")
    log = result.daily_logs[day - 1]
    return {
        "pages": log.cumulative_pages,
        "xp": log.cumulative_xp,
        "level": log.level,
        "longest_streak": log.longest_streak,
        "freeze_uses": log.cumulative_freezes,
        "books": log.cumulative_books,
        "streak_breaks": log.cumulative_breaks,
        "qualified_days": log.cumulative_qualified_days,
    }


# ─── Monte Carlo ──────────────────────────────────────────────────
@dataclass
class MetricDistribution:
    """Bir metriğin Monte Carlo dağılım özeti."""

    mean: float
    std: float
    median: float
    p10: float
    p90: float
    min: float
    max: float


@dataclass
class MonteCarloReport:
    """Bir persona için, `day`. gün itibarıyla N koşunun dağılımları."""

    persona_name: str
    runs: int
    day: int
    metrics: dict[str, MetricDistribution]


def _summarize(values: Sequence[float]) -> MetricDistribution:
    if len(values) < 2:
        raise ValueError("Dağılım özeti için en az 2 koşu gerekir.")
    deciles = statistics.quantiles(values, n=10)  # 9 kesim noktası: P10 ... P90
    return MetricDistribution(
        mean=statistics.mean(values), std=statistics.stdev(values),
        median=statistics.median(values), p10=deciles[0], p90=deciles[-1],
        min=min(values), max=max(values),
    )


def run_monte_carlo(
    persona: ReadingPersona,
    horizons: Sequence[int] = (30, 60, 90),
    runs: int = 1000,
    seed: int = 42,
    freeze_credits_per_week: int = FREEZE_CREDITS_PER_WEEK,
    min_pages_for_streak: int = MIN_PAGES_FOR_STREAK,
) -> dict[int, MonteCarloReport]:
    """
    Her koşu en uzun ufuk kadar simüle edilir; daha kısa ufuklar aynı koşunun
    ön eki olarak okunur (30/60/90 günlük tablolar birbiriyle tutarlıdır).
    """
    if runs < 2:
        raise ValueError("En az 2 koşu gerekir.")
    sorted_horizons = sorted(set(horizons))
    master = random.Random(seed)
    samples: dict[int, dict[str, list[float]]] = {
        h: {m: [] for m in METRIC_NAMES} for h in sorted_horizons
    }
    for _ in range(runs):
        res = simulate_user(
            persona, days=sorted_horizons[-1], rng=random.Random(master.randrange(2**31)),
            freeze_credits_per_week=freeze_credits_per_week,
            min_pages_for_streak=min_pages_for_streak,
        )
        for h in sorted_horizons:
            for name, value in metrics_at(res, h).items():
                samples[h][name].append(float(value))
    return {
        h: MonteCarloReport(
            persona_name=persona.name, runs=runs, day=h,
            metrics={m: _summarize(samples[h][m]) for m in METRIC_NAMES},
        )
        for h in sorted_horizons
    }


def run_all_monte_carlo(
    horizons: Sequence[int] = (30, 60, 90),
    runs: int = 1000,
    seed: int = 42,
    freeze_credits_per_week: int = FREEZE_CREDITS_PER_WEEK,
    min_pages_for_streak: int = MIN_PAGES_FOR_STREAK,
) -> dict[str, dict[int, MonteCarloReport]]:
    """Tüm personalar için Monte Carlo simülasyonunu çalıştırır."""
    return {
        p.name: run_monte_carlo(p, horizons, runs, seed,
                                freeze_credits_per_week, min_pages_for_streak)
        for p in ALL_PERSONAS
    }


def compare_personas(
    days: int = 90,
    seed: int = 42,
    freeze_credits_per_week: int = FREEZE_CREDITS_PER_WEEK,
    min_pages_for_streak: int = MIN_PAGES_FOR_STREAK,
) -> dict[str, SimulationResult]:
    """Üç personayı tek (deterministik) koşuyla simüle eder; her persona kendi alt tohumunu alır."""
    master = random.Random(seed)
    results: dict[str, SimulationResult] = {}
    for persona in ALL_PERSONAS:
        results[persona.name] = simulate_user(
            persona, days=days, seed=master.randrange(2**31),
            freeze_credits_per_week=freeze_credits_per_week,
            min_pages_for_streak=min_pages_for_streak,
        )
    return results


# ─── Çıktı biçimlendirme (Türkçe sayı biçimi: 1.234,5) ────────────
def _tr(x: float, nd: int = 0) -> str:
    s = f"{x:,.{nd}f}"
    return s.replace(",", "§").replace(".", ",").replace("§", ".")


def _pm(d: MetricDistribution, nd: int = 0) -> str:
    return f"{_tr(d.mean, nd)} ± {_tr(d.std, nd)}"


def _render_markdown(
    title: str,
    header: Sequence[str],
    rows: list[tuple[str, list[str]]],
) -> str:
    out = [
        f"#### {title}",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
    ]
    out.extend(
        "| " + " | ".join([f"**{label}**", *vals]) + " |"
        for label, vals in rows
    )
    return "\n".join(out)


def _render_plain(
    title: str,
    header: Sequence[str],
    rows: list[tuple[str, list[str]]],
) -> str:
    widths = [34] + [24] * (len(header) - 1)
    line = " | ".join(
        h.ljust(w) if i == 0 else h.rjust(w)
        for i, (h, w) in enumerate(zip(header, widths, strict=True))
    )
    divider = "-" * len(line)
    out = [title, divider, line, divider]
    for label, vals in rows:
        cells = [label.ljust(widths[0])] + [
            v.rjust(w) for v, w in zip(vals, widths[1:], strict=True)
        ]
        out.append(" | ".join(cells))
    out.append(divider)
    return "\n".join(out)


def _render(
    title: str,
    header: Sequence[str],
    rows: list[tuple[str, list[str]]],
    markdown: bool,
) -> str:
    if markdown:
        return _render_markdown(title, header, rows)
    return _render_plain(title, header, rows)


_SHORT = ["Casual", "Regular", "Hardcore"]
_REFERENCE_ROW_SPECS = (
    ("Toplam Okunan Sayfa", lambda x: _tr(x["pages"])),
    ("Toplam Kazanılan XP", lambda x: _tr(x["xp"])),
    ("Ulaşılan Seviye", lambda x: f"Level {x['level']}"),
    ("Bitirilen Kitap", lambda x: str(x["books"])),
    ("En Uzun Streak (gün)", lambda x: str(x["longest_streak"])),
    ("Kullanılan Freeze", lambda x: str(x["freeze_uses"])),
    ("Kırılan Streak (sıfırlanma)", lambda x: str(x["streak_breaks"])),
)
_MC_ROW_SPECS = (
    ("Toplam Okunan Sayfa", lambda r: _pm(r.metrics["pages"])),
    ("Toplam Kazanılan XP", lambda r: _pm(r.metrics["xp"])),
    (
        "Seviye: medyan (P10–P90)",
        lambda r: (
            f"{_tr(r.metrics['level'].median)} "
            f"({_tr(r.metrics['level'].p10)}–{_tr(r.metrics['level'].p90)})"
        ),
    ),
    ("Bitirilen Kitap", lambda r: _pm(r.metrics["books"], 1)),
    ("En Uzun Streak (gün)", lambda r: _pm(r.metrics["longest_streak"], 1)),
    ("Kullanılan Freeze", lambda r: _pm(r.metrics["freeze_uses"], 1)),
    ("Kırılan Streak (sıfırlanma)", lambda r: _pm(r.metrics["streak_breaks"], 1)),
    ("Nitelikli Gün (≥ eşik)", lambda r: _pm(r.metrics["qualified_days"], 1)),
)


def format_reference_table(
    results: dict[str, SimulationResult],
    day: int,
    markdown: bool = False,
) -> str:
    """Deterministik referans koşusu sonuçlarını tablo olarak biçimlendirir."""
    rs = list(results.values())
    m = [metrics_at(r, day) for r in rs]
    dr = [r.daily_logs[day - 1].cumulative_days_read for r in rs]
    rows = [(label, [fmt(x) for x in m]) for label, fmt in _REFERENCE_ROW_SPECS]
    rows.append(("Okunan / Atlanan Gün", [f"{a} / {day - a}" for a in dr]))
    return _render(f"Deterministik referans koşusu — {day}. gün",
                   ["Metrik", *_SHORT], rows, markdown)


def format_monte_carlo_table(
    reports: dict[str, dict[int, MonteCarloReport]],
    day: int,
    markdown: bool = False,
) -> str:
    """Monte Carlo dağılım raporlarını tablo olarak biçimlendirir."""
    rep = [reports[name][day] for name in reports]
    runs = rep[0].runs
    rows = [(label, [fmt(r) for r in rep]) for label, fmt in _MC_ROW_SPECS]
    return _render(f"{_tr(runs)} koşu, {day}. gün — ortalama ± standart sapma",
                   ["Metrik", *_SHORT], rows, markdown)


# ─── Komut satırı ─────────────────────────────────────────────────
def main(argv: Sequence[str] | None = None) -> None:
    """Simülatör CLI giriş noktası."""
    parser = argparse.ArgumentParser(
        description="BookReads gamification simülatörü (deterministik + Monte Carlo)")
    parser.add_argument("--days", type=int, default=90, help="tek ufuk (gün); --all ile 30/60/90")
    parser.add_argument("--all", action="store_true", help="30, 60 ve 90 günlük tabloları üret")
    parser.add_argument("--runs", type=int, default=1000, help="Monte Carlo koşu sayısı")
    parser.add_argument("--seed", type=int, default=42, help="ana tohum")
    parser.add_argument("--min-pages", type=int, default=MIN_PAGES_FOR_STREAK,
                        help="streak için günlük asgari sayfa")
    parser.add_argument("--freeze-per-week", type=int, default=FREEZE_CREDITS_PER_WEEK,
                        help="haftalık freeze kredisi")
    parser.add_argument("--markdown", action="store_true", help="Markdown tablo çıktısı")
    args = parser.parse_args(argv)

    horizons = (30, 60, 90) if args.all else (args.days,)
    ref = compare_personas(days=horizons[-1], seed=args.seed,
                           freeze_credits_per_week=args.freeze_per_week,
                           min_pages_for_streak=args.min_pages)
    mc = run_all_monte_carlo(horizons, args.runs, args.seed,
                             args.freeze_per_week, args.min_pages)

    print(f"# Parametreler: seed={args.seed}, runs={args.runs}, "
          f"min_pages={args.min_pages}, freeze_per_week={args.freeze_per_week}, "
          f"horizons={list(horizons)}")
    for h in horizons:
        print()
        print(format_monte_carlo_table(mc, h, args.markdown))
    for h in horizons:
        print()
        print(format_reference_table(ref, h, args.markdown))


if __name__ == "__main__":  # pragma: no cover
    main()
