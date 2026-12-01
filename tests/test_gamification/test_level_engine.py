"""
BookReads Seviye Motoru Birim Testleri
Eşikler, marjinal maliyet, ilerleme yüzdesi, seviye atlama tespiti.
"""
import math

import pytest

from app.core.gamification.level_engine import (
    LevelProgress,
    calculate_level,
    did_level_up,
    level_threshold,
    levels_gained,
    marginal_level_cost,
)


class TestCalculateLevel:
    def test_initial_level(self):
        assert calculate_level(0) == (1, 100, 100, 0.0)

    def test_level_two_boundary(self):
        assert calculate_level(99).level == 1
        assert calculate_level(100) == (2, 400, 300, 0.0)

    def test_mid_level_progress(self):
        assert calculate_level(250) == (2, 400, 150, 50.0)

    def test_contract_example_1450_xp(self):
        result = calculate_level(1450)
        assert result == (4, 1600, 150, 78.57)

    def test_level_9_to_10(self):
        assert calculate_level(8099).level == 9
        assert calculate_level(8100).level == 10

    def test_high_level(self):
        assert calculate_level(10_000) == (11, 12_100, 2_100, 0.0)

    def test_result_is_named_and_unpackable(self):
        result = calculate_level(1450)
        assert isinstance(result, LevelProgress)
        level, nxt, needed, pct = result
        assert (result.level, result.next_level_threshold,
                result.xp_to_next_level, result.progress_pct) == (level, nxt, needed, pct)

    def test_negative_xp_raises(self):
        with pytest.raises(ValueError, match="negatif"):
            calculate_level(-10)

    def test_matches_floor_sqrt_formula_everywhere(self):
        """Tam sayı formülü, rapordaki floor(0,1·√XP)+1 formülüyle her yerde aynı sonucu verir."""
        for xp in range(0, 30_000):
            assert calculate_level(xp).level == math.isqrt(xp) // 10 + 1

    def test_progress_is_in_range(self):
        for xp in range(0, 25_000, 37):
            assert 0.0 <= calculate_level(xp).progress_pct < 100.0


class TestThresholds:
    def test_threshold_examples(self):
        assert [level_threshold(n) for n in (1, 2, 3, 4, 5, 10, 11)] == [
            0, 100, 400, 900, 1600, 8100, 10_000]

    def test_marginal_cost_examples(self):
        assert marginal_level_cost(1) == 100
        assert marginal_level_cost(2) == 300
        assert marginal_level_cost(5) == 900
        assert marginal_level_cost(9) == 1700    # 1.900 değil
        assert marginal_level_cost(10) == 1900

    def test_marginal_cost_matches_threshold_difference(self):
        for level in range(1, 200):
            assert marginal_level_cost(level) == level_threshold(level + 1) - level_threshold(level)

    def test_each_level_costs_200_more_than_previous(self):
        for level in range(1, 100):
            assert marginal_level_cost(level + 1) - marginal_level_cost(level) == 200

    def test_thresholds_are_consistent_with_level_function(self):
        for xp in range(0, 25_000, 37):
            result = calculate_level(xp)
            assert level_threshold(result.level) <= xp < level_threshold(result.level + 1)
            assert result.next_level_threshold == level_threshold(result.level + 1)
            assert result.xp_to_next_level == result.next_level_threshold - xp

    @pytest.mark.parametrize("bad", [0, -1, -50])
    def test_invalid_level_raises(self, bad):
        with pytest.raises(ValueError):
            level_threshold(bad)
        with pytest.raises(ValueError):
            marginal_level_cost(bad)


class TestLevelUpDetection:
    def test_no_level_up_inside_same_level(self):
        assert levels_gained(100, 399) == 0
        assert did_level_up(100, 399) is False

    def test_single_level_up_on_exact_threshold(self):
        assert levels_gained(99, 100) == 1
        assert did_level_up(99, 100) is True

    def test_multiple_levels_in_one_step(self):
        assert levels_gained(0, 900) == 3    # L1 -> L4

    def test_zero_gain(self):
        assert levels_gained(500, 500) == 0

    def test_decreasing_xp_raises(self):
        with pytest.raises(ValueError):
            levels_gained(500, 499)
        with pytest.raises(ValueError):
            did_level_up(500, 499)

    def test_negative_xp_raises(self):
        with pytest.raises(ValueError):
            levels_gained(-1, 10)
