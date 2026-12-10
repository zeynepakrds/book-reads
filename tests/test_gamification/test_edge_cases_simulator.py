"""
Hafta 4 — Uç Durum Matrisi: Simülatör
Başlangıç günü, uç persona parametreleri, uzun koşular ve tohum davranışı.
Matris belgesi: docs/05_edge_case_matrix.md
"""
import random
from datetime import date

import pytest

from app.core.gamification.simulator import (
    CASUAL_READER,
    REGULAR_READER,
    ReadingPersona,
    _summarize,
    compare_personas,
    simulate_user,
)


def _fixed_persona(pages: float, skip: float = 0.0, target: int = 10) -> ReadingPersona:
    return ReadingPersona(
        name="Sabit", daily_pages_mean=pages, daily_pages_std=0.0, daily_target=target,
        skip_probability=skip, avg_book_pages=200, quiz_accuracy=0.5, quiz_questions_per_book=4,
    )


class TestPersonaExtremes:
    def test_reading_one_page_a_day_earns_xp_but_never_a_streak(self):
        result = simulate_user(_fixed_persona(1.0, target=0), days=30, seed=1)
        assert result.total_pages_read == 30
        assert result.total_xp_earned == 30           # 1 sayfa = 1 XP, hedef/streak bonusu yok
        assert result.longest_streak == 0 and result.freeze_uses == 0

    def test_exactly_ten_pages_a_day_keeps_a_perfect_streak(self):
        result = simulate_user(_fixed_persona(10.0), days=40, seed=1)
        assert result.final_streak == 40 and result.streak_breaks == 0

    def test_huge_daily_reading_hits_the_cap_every_day(self):
        result = simulate_user(_fixed_persona(5000.0, target=10), days=10, seed=1)
        assert all(log.base_xp == 200 for log in result.daily_logs)

    def test_lowering_the_streak_threshold_to_one_page_counts_every_reading_day(self):
        result = simulate_user(_fixed_persona(1.0), days=10, seed=1, min_pages_for_streak=1)
        assert result.final_streak == 10


class TestStartDateAndLength:
    @pytest.mark.parametrize("start", [date(2026, 1, 5), date(2026, 1, 1), date(2028, 2, 27)])
    def test_any_start_weekday_keeps_the_weekly_freeze_rule(self, start):
        result = simulate_user(CASUAL_READER, days=60, start_date=start, seed=3)
        weeks = {}
        for log in result.daily_logs:
            if log.freeze_used:
                key = log.date.isocalendar()[:2]
                weeks[key] = weeks.get(key, 0) + 1
        assert all(count <= 1 for count in weeks.values())

    def test_a_ten_year_simulation_keeps_all_invariants(self):
        result = simulate_user(REGULAR_READER, days=3650, seed=9)
        assert result.total_days == 3650 and len(result.daily_logs) == 3650
        assert result.total_xp_earned == sum(log.total_day_xp for log in result.daily_logs)
        assert result.books_completed == result.total_pages_read // REGULAR_READER.avg_book_pages
        assert result.final_level == result.daily_logs[-1].level

    def test_simulation_crosses_new_year_and_leap_day_without_errors(self):
        result = simulate_user(_fixed_persona(20.0), days=120, start_date=date(2027, 12, 1), seed=1)
        assert result.final_streak == 120
        assert any(log.date == date(2028, 2, 29) for log in result.daily_logs)


class TestRandomness:
    def test_explicit_rng_takes_precedence_over_the_seed(self):
        a = simulate_user(REGULAR_READER, days=30, seed=1, rng=random.Random(99))
        b = simulate_user(REGULAR_READER, days=30, seed=2, rng=random.Random(99))
        assert a.total_xp_earned == b.total_xp_earned

    def test_different_seeds_give_different_results(self):
        xp = {simulate_user(REGULAR_READER, days=60, seed=s).total_xp_earned for s in range(10)}
        assert len(xp) > 1

    def test_each_persona_gets_its_own_sub_seed(self):
        results = compare_personas(days=30, seed=5)
        assert len({r.total_pages_read for r in results.values()}) == 3

    def test_summary_of_a_single_value_raises(self):
        with pytest.raises(ValueError, match="en az 2"):
            _summarize([1.0])
