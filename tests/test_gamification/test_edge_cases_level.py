"""
Hafta 4 — Uç Durum Matrisi: Seviye motoru
Her seviye eşiğinde sınır değer analizi, çok büyük XP değerleri ve veritabanı sınırları.
Matris belgesi: docs/05_edge_case_matrix.md
"""
import math

import pytest

from app.core.gamification.level_engine import (
    calculate_level,
    did_level_up,
    level_threshold,
    levels_gained,
)

POSTGRES_INTEGER_MAX = 2_147_483_647   # user_gamification.total_xp INTEGER sütununun üst sınırı


class TestBoundaryValueAnalysis:
    @pytest.mark.parametrize("level", range(2, 201))
    def test_one_xp_below_exactly_at_and_one_above_every_threshold(self, level):
        threshold = level_threshold(level)
        assert calculate_level(threshold - 1).level == level - 1
        assert calculate_level(threshold).level == level
        assert calculate_level(threshold + 1).level == level

    @pytest.mark.parametrize("level", [1, 2, 10, 50, 100])
    def test_progress_is_zero_exactly_at_threshold(self, level):
        assert calculate_level(level_threshold(level)).progress_pct == 0.0

    @pytest.mark.parametrize("level", [1, 2, 10, 50, 100])
    def test_progress_just_below_next_level_is_below_100(self, level):
        nearly_next = level_threshold(level + 1) - 1
        result = calculate_level(nearly_next)
        assert result.level == level
        assert result.xp_to_next_level == 1
        assert 99.0 <= result.progress_pct < 100.0


class TestExtremeValues:
    def test_integer_formula_has_no_float_error_on_perfect_squares(self):
        for n in range(1, 200_000, 997):
            xp = 100 * n * n          # tam seviye eşiği: Level = n + 1
            assert calculate_level(xp).level == n + 1
            assert calculate_level(xp - 1).level == n

    def test_very_large_xp_matches_exact_integer_math(self):
        xp = 10 ** 15 + 12_345
        assert calculate_level(xp).level == math.isqrt(xp // 100) + 1

    def test_postgres_integer_max_is_handled(self):
        result = calculate_level(POSTGRES_INTEGER_MAX)
        assert result.level == math.isqrt(POSTGRES_INTEGER_MAX // 100) + 1
        assert 0.0 <= result.progress_pct < 100.0
        assert result.xp_to_next_level > 0

    def test_progress_stays_below_100_up_to_the_database_limit(self):
        top_level = calculate_level(POSTGRES_INTEGER_MAX).level
        for level in range(1, top_level, 37):
            assert calculate_level(level_threshold(level + 1) - 1).progress_pct < 100.0


class TestLevelUpDetectionEdges:
    def test_a_huge_xp_gain_jumps_many_levels(self):
        assert levels_gained(0, 10_000) == 10   # Level 1 -> Level 11

    def test_gain_of_exactly_one_xp_can_level_up(self):
        assert did_level_up(level_threshold(5) - 1, level_threshold(5)) is True

    def test_zero_xp_gain_never_levels_up(self):
        assert did_level_up(0, 0) is False
        assert did_level_up(level_threshold(5), level_threshold(5)) is False

    def test_negative_before_value_raises(self):
        with pytest.raises(ValueError):
            did_level_up(-1, 0)
