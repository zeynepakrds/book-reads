"""
Hafta 4 — Uç Durum Matrisi: XP motoru
Girdi doğrulama, sınır değerler, çok büyük girdiler ve bonus kuralları.
Matris belgesi: docs/05_edge_case_matrix.md
"""
import pytest

from app.core.gamification.xp_engine import (
    calculate_book_completion_xp,
    calculate_quiz_xp,
    calculate_reading_xp,
    cumulative_base_xp_x10,
    daily_streak_bonus,
    daily_target_bonus,
)


class TestInputValidation:
    def test_negative_already_read_today_raises(self):
        with pytest.raises(ValueError, match="negatif"):
            calculate_reading_xp(pages_read=10, already_read_today=-1)

    def test_negative_streak_before_raises(self):
        with pytest.raises(ValueError, match="negatif"):
            calculate_reading_xp(pages_read=10, streak_before=-1)
        with pytest.raises(ValueError, match="negatif"):
            daily_streak_bonus(10, streak_before=-5)

    @pytest.mark.parametrize("pages", [0, -1, -1000])
    def test_book_with_non_positive_pages_raises(self, pages):
        with pytest.raises(ValueError, match="pozitif"):
            calculate_book_completion_xp(pages)

    def test_quiz_with_no_questions_gives_zero_xp(self):
        assert calculate_quiz_xp(0, 0) == 0

    def test_quiz_negative_total_raises(self):
        with pytest.raises(ValueError):
            calculate_quiz_xp(0, -1)


class TestExtremeValues:
    def test_huge_page_count_is_capped_not_overflowing(self):
        result = calculate_reading_xp(pages_read=10 ** 9, daily_target=10, streak_before=10 ** 6)
        assert result["base_xp"] == 200
        assert result["reading_total_xp"] == 200 + 15 + 50

    def test_one_more_page_after_the_cap_gives_nothing(self):
        result = calculate_reading_xp(pages_read=1, already_read_today=500)
        assert result["reading_total_xp"] == 0

    def test_page_just_before_the_cap_gives_partial_xp(self):
        # 499 -> 500 sayfa: 199 -> 200 XP
        assert calculate_reading_xp(pages_read=1, already_read_today=499)["base_xp"] == 1

    def test_one_page_at_a_time_never_exceeds_daily_cap(self):
        total = 0
        for already in range(0, 700):
            total += calculate_reading_xp(pages_read=1, already_read_today=already)["base_xp"]
        assert total == 200


class TestDailyTargetBoundary:
    @pytest.mark.parametrize("pages,expected", [(19, 0), (20, 15), (21, 15)])
    def test_target_bonus_exactly_at_threshold(self, pages, expected):
        assert daily_target_bonus(pages, daily_target=20) == expected

    @pytest.mark.parametrize("target", [0, -1, -20])
    def test_non_positive_target_never_gives_bonus(self, target):
        assert daily_target_bonus(10_000, daily_target=target) == 0

    def test_target_of_one_page(self):
        assert calculate_reading_xp(pages_read=1, daily_target=1)["target_bonus_xp"] == 15

    def test_target_bonus_appears_only_in_the_crossing_session(self):
        sessions = [(5, 0), (10, 5), (10, 15), (50, 25)]   # (sayfa, öncesinde okunan)
        bonuses = [calculate_reading_xp(p, 20, a)["target_bonus_xp"] for p, a in sessions]
        assert bonuses == [0, 0, 15, 0]


class TestStreakBonusThreshold:
    def test_custom_min_pages_changes_when_today_counts(self):
        # 6 sayfa: eşik 5 iken bugün nitelikli (7. gün -> %10), eşik 10 iken değil
        assert daily_streak_bonus(60, streak_before=6, min_pages=5) == 6
        assert daily_streak_bonus(60, streak_before=6, min_pages=100) == 0

    def test_calculate_reading_xp_forwards_min_pages(self):
        # 50 sayfa, bugünden önce 6 günlük seri: eşik 10 iken bugün 7. gün olur (%10 -> 5 XP)
        normal = calculate_reading_xp(pages_read=50, streak_before=6, min_pages=10)
        strict = calculate_reading_xp(pages_read=50, streak_before=6, min_pages=60)
        assert normal["streak_multiplier_xp"] == 5
        assert strict["streak_multiplier_xp"] == 0   # 50 < 60: bugün nitelikli değil


class TestDailyBaseMonotonicity:
    def test_marginal_xp_never_increases(self):
        """Azalan getiri: sayfa başına marjinal XP (x10) hiçbir zaman artmaz; tavandan sonra 0'dır."""
        previous = cumulative_base_xp_x10(1) - cumulative_base_xp_x10(0)
        for pages in range(2, 800):
            marginal = cumulative_base_xp_x10(pages) - cumulative_base_xp_x10(pages - 1)
            assert 0 <= marginal <= previous
            previous = marginal
        assert previous == 0
