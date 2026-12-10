"""
BookReads Streak / Freeze Durum Makinesi Testleri
Tek günlük kurallar, haftalık yenileme ve backend'in "kaçırılan günleri yeniden oynatma"
(settle_until) yönteminin simülatörün gün gün işlemesiyle eşdeğerliği.
"""
import random
from datetime import date, timedelta

import pytest

from gamification.streak import (
    StreakState,
    process_day,
    settle_until,
)

MONDAY = date(2026, 1, 5)
assert MONDAY.weekday() == 0


def _run(state, days_qualified, start, freeze_per_week=1):
    """Ardışık günleri sırayla işler; (state, outcome listesi) döner."""
    outcomes = []
    d = start
    for q in days_qualified:
        o = process_day(state, d, q, freeze_per_week)
        state = o.state
        outcomes.append(o)
        d += timedelta(days=1)
    return state, outcomes


class TestSingleDayRules:
    def test_qualified_day_increments_streak(self):
        o = process_day(StreakState(), MONDAY, True)
        assert o.state.current_streak == 1
        assert o.state.longest_streak == 1
        assert not o.freeze_used and not o.streak_broken

    def test_unqualified_day_without_streak_changes_nothing(self):
        o = process_day(StreakState(freeze_credits=1), MONDAY + timedelta(days=1), False)
        assert o.state.current_streak == 0
        assert o.state.freeze_credits == 1          # freeze boşuna harcanmaz
        assert not o.freeze_used and not o.streak_broken

    def test_unqualified_day_with_streak_uses_freeze_and_keeps_streak(self):
        s = StreakState(current_streak=5, longest_streak=5, freeze_credits=1,
                        settled_through=MONDAY)
        o = process_day(s, MONDAY + timedelta(days=1), False)
        assert o.freeze_used
        assert o.state.current_streak == 5          # korunur, artmaz
        assert o.state.freeze_credits == 0

    def test_unqualified_day_without_freeze_resets_streak(self):
        s = StreakState(current_streak=5, longest_streak=5, freeze_credits=0,
                        settled_through=MONDAY)
        o = process_day(s, MONDAY + timedelta(days=1), False)
        assert o.streak_broken and not o.freeze_used
        assert o.state.current_streak == 0
        assert o.state.longest_streak == 5          # rekor silinmez

    def test_20_pages_then_5_pages_then_20_pages(self):
        """Aktif streak varken 10 sayfa altı okuma freeze harcar; seri sürer."""
        state, out = _run(StreakState(), [True, False, True], MONDAY + timedelta(days=1))
        assert [o.state.current_streak for o in out] == [1, 1, 2]
        assert [o.freeze_used for o in out] == [False, True, False]

    def test_two_misses_in_one_week_break_the_streak(self):
        start = MONDAY + timedelta(days=1)   # Salı
        state, out = _run(StreakState(), [True, True, False, False, True], start)
        assert [o.freeze_used for o in out] == [False, False, True, False, False]
        assert [o.streak_broken for o in out] == [False, False, False, True, False]
        assert state.current_streak == 1
        assert state.longest_streak == 2

    def test_freeze_replenishes_on_monday(self):
        """Pazar freeze harcanır, Pazartesi yeniden 1 kredi gelir ve tekrar harcanabilir."""
        sunday = MONDAY - timedelta(days=1)
        s = StreakState(current_streak=3, longest_streak=3, freeze_credits=1, settled_through=sunday - timedelta(days=1))
        o1 = process_day(s, sunday, False)
        assert o1.freeze_used and o1.state.freeze_credits == 0
        o2 = process_day(o1.state, MONDAY, False)
        assert o2.freeze_used and not o2.streak_broken
        assert o2.state.current_streak == 3

    def test_credits_do_not_accumulate_across_weeks(self):
        state, _ = _run(StreakState(freeze_credits=1), [True] * 21, MONDAY)
        assert state.freeze_credits == 1

    def test_freeze_per_week_zero_means_no_protection(self):
        s = StreakState(current_streak=4, freeze_credits=0, settled_through=MONDAY)
        o = process_day(s, MONDAY + timedelta(days=1), False, freeze_per_week=0)
        assert o.streak_broken

    def test_days_must_be_sequential(self):
        s = StreakState(settled_through=MONDAY)
        with pytest.raises(ValueError, match="sırayla"):
            process_day(s, MONDAY + timedelta(days=2), True)
        with pytest.raises(ValueError, match="sırayla"):
            process_day(s, MONDAY, True)

    def test_negative_freeze_per_week_raises(self):
        with pytest.raises(ValueError):
            process_day(StreakState(), MONDAY, True, freeze_per_week=-1)


class TestWeeklyFreezeProperty:
    @pytest.mark.parametrize("seed", range(20))
    def test_at_most_one_freeze_per_iso_week(self, seed):
        rng = random.Random(seed)
        start = date(2026, 1, 1)
        flags = [rng.random() < 0.6 for _ in range(120)]
        _, outcomes = _run(StreakState(), flags, start)
        per_week = {}
        for i, o in enumerate(outcomes):
            if o.freeze_used:
                week = (start + timedelta(days=i)).isocalendar()[:2]
                per_week[week] = per_week.get(week, 0) + 1
        assert all(count <= 1 for count in per_week.values())

    @pytest.mark.parametrize("seed", range(20))
    def test_streak_never_exceeds_qualified_days(self, seed):
        rng = random.Random(100 + seed)
        flags = [rng.random() < 0.7 for _ in range(90)]
        state, _ = _run(StreakState(), flags, date(2026, 1, 1))
        assert state.longest_streak <= sum(flags)
        assert state.current_streak <= state.longest_streak


class TestSettleUntilEquivalence:
    """Backend (tembel yeniden oynatma) == simülatör (her günü işleme)."""

    @pytest.mark.parametrize("seed", range(40))
    @pytest.mark.parametrize("freeze_per_week", [0, 1, 2])
    def test_lazy_replay_equals_eager(self, seed, freeze_per_week):
        rng = random.Random(seed)
        start = date(2026, 1, 1) + timedelta(days=rng.randrange(7))
        n = 75
        flags = [rng.random() < 0.45 for _ in range(n)]
        end = start + timedelta(days=n - 1)

        eager, _ = _run(StreakState(freeze_credits=freeze_per_week), flags, start, freeze_per_week)

        lazy = StreakState(freeze_credits=freeze_per_week)
        for i, q in enumerate(flags):
            if q:
                day = start + timedelta(days=i)
                lazy, _ = settle_until(lazy, day, freeze_per_week)
                lazy = process_day(lazy, day, True, freeze_per_week).state
        lazy, _ = settle_until(lazy, end + timedelta(days=1), freeze_per_week)

        assert lazy.current_streak == eager.current_streak
        assert lazy.longest_streak == eager.longest_streak
        assert lazy.freeze_credits == eager.freeze_credits

    def test_settle_does_not_process_today(self):
        s = StreakState(current_streak=2, longest_streak=2, freeze_credits=1,
                        settled_through=MONDAY)
        settled, outcomes = settle_until(s, MONDAY + timedelta(days=1))
        assert settled == s and outcomes == []

    def test_settle_with_gap_uses_one_freeze_then_breaks(self):
        s = StreakState(current_streak=4, longest_streak=4, freeze_credits=1,
                        settled_through=MONDAY + timedelta(days=1))  # Salı nitelikli
        settled, outcomes = settle_until(s, MONDAY + timedelta(days=6))  # bugün Pazar; Çar, Per, Cum, Cts kaçırıldı
        assert [o.freeze_used for o in outcomes] == [True, False, False, False]
        assert settled.current_streak == 0
        assert outcomes[1].streak_broken

    def test_settle_without_activity_is_noop(self):
        s = StreakState()
        settled, outcomes = settle_until(s, MONDAY)
        assert settled == s and outcomes == []

    def test_settle_rejects_past_dates(self):
        s = StreakState(settled_through=MONDAY)
        with pytest.raises(ValueError):
            settle_until(s, MONDAY - timedelta(days=1))
