"""
Hafta 4 — Uç Durum Matrisi: Streak motoru
Uzun ara, tekrarlanan istekler (idempotency), farklı freeze hakları, XP entegrasyonu
ve gece kuşu / Pazartesi sınırı.
Matris belgesi: docs/05_edge_case_matrix.md
"""
from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.gamification.streak_engine import (
    StreakAction,
    StreakState,
    compute_effective_date,
    settle_until,
    streak_percent,
    update_streak,
)
from app.core.gamification.xp_engine import calculate_reading_xp

MONDAY = date(2026, 1, 5)
ISTANBUL = "Europe/Istanbul"


def _utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class TestLongAbsence:
    def test_three_year_absence_breaks_the_streak_exactly_once(self):
        state = StreakState(current_streak=9, longest_streak=9, freeze_credits=1, settled_through=MONDAY)
        settled, outcomes = settle_until(state, MONDAY + timedelta(days=1096))
        actions = [o.action for o in outcomes]
        assert len(outcomes) == 1095
        assert actions.count(StreakAction.FREEZE) == 1
        assert actions.count(StreakAction.RESET) == 1
        assert actions.count(StreakAction.KEEP) == 1093
        assert settled.current_streak == 0 and settled.longest_streak == 9

    def test_returning_after_a_long_absence_starts_again_from_one(self):
        state = StreakState(current_streak=40, longest_streak=40, freeze_credits=1, settled_through=MONDAY)
        update = update_streak(state, MONDAY + timedelta(days=400), pages_today_total=25)
        assert update.state.current_streak == 1
        assert update.state.longest_streak == 40
        assert len(update.reset_days) == 1


class TestIdempotency:
    def test_repeating_the_same_update_changes_nothing(self):
        today = MONDAY + timedelta(days=3)
        first = update_streak(StreakState(), today, pages_today_total=15)
        again = update_streak(first.state, today, pages_today_total=15)
        assert again.state == first.state
        assert again.is_extended is False

    def test_settling_twice_is_the_same_as_settling_once(self):
        state = StreakState(current_streak=5, longest_streak=5, freeze_credits=1, settled_through=MONDAY)
        once, outcomes = settle_until(state, MONDAY + timedelta(days=4))
        twice, more = settle_until(once, MONDAY + timedelta(days=4))
        assert twice == once and more == [] and len(outcomes) == 3

    def test_below_threshold_requests_never_extend_but_accumulate(self):
        today = MONDAY
        state = StreakState()
        flags = []
        for total in (3, 6, 9, 10, 20):
            update = update_streak(state, today, pages_today_total=total)
            state = update.state
            flags.append(update.is_extended)
        assert flags == [False, False, False, True, False]
        assert state.current_streak == 1


class TestFreezeAllowance:
    def test_two_credits_per_week_save_two_misses_but_not_three(self):
        state = StreakState(current_streak=4, longest_streak=4, freeze_credits=2, settled_through=MONDAY)
        _, outcomes = settle_until(state, MONDAY + timedelta(days=4), freeze_per_week=2)
        assert [o.action for o in outcomes] == [
            StreakAction.FREEZE, StreakAction.FREEZE, StreakAction.RESET]

    def test_no_credits_at_all_breaks_on_the_first_miss(self):
        state = StreakState(current_streak=4, longest_streak=4, freeze_credits=0, settled_through=MONDAY)
        _, outcomes = settle_until(state, MONDAY + timedelta(days=2), freeze_per_week=0)
        assert outcomes[0].action is StreakAction.RESET

    def test_a_freeze_day_does_not_increase_the_streak(self):
        state = StreakState(current_streak=1, longest_streak=1, freeze_credits=1, settled_through=MONDAY)
        settled, outcomes = settle_until(state, MONDAY + timedelta(days=2))
        assert outcomes[0].action is StreakAction.FREEZE
        assert settled.current_streak == 1


class TestStreakAndXpIntegration:
    def test_freeze_keeps_the_multiplier_tier_for_the_next_day(self):
        """29 günlük seri + 1 freeze günü + okuma: seri 30 olur ve %25 bonus uygulanır."""
        tuesday = MONDAY + timedelta(days=1)
        state = StreakState(current_streak=29, longest_streak=29, freeze_credits=1, settled_through=tuesday)
        thursday = MONDAY + timedelta(days=3)
        settled, _ = settle_until(state, thursday)
        assert settled.current_streak == 29                       # freeze günü seriyi artırmadı
        xp = calculate_reading_xp(pages_read=20, streak_before=settled.current_streak)
        assert xp["streak_multiplier_xp"] == 5                    # 20 * 25 // 100
        assert update_streak(state, thursday, pages_today_total=20).state.current_streak == 30

    def test_a_reset_streak_loses_the_multiplier(self):
        state = StreakState(current_streak=40, longest_streak=40, freeze_credits=0, settled_through=MONDAY)
        settled, _ = settle_until(state, MONDAY + timedelta(days=3))
        xp = calculate_reading_xp(pages_read=20, streak_before=settled.current_streak)
        assert settled.current_streak == 0 and xp["streak_multiplier_xp"] == 0

    @pytest.mark.parametrize("huge", [10 ** 6, 10 ** 12])
    def test_streak_percent_is_capped_for_huge_streaks(self, huge):
        assert streak_percent(huge) == 25


class TestNightOwlAndMondayBoundary:
    def test_monday_after_midnight_belongs_to_sunday_and_does_not_refill_freeze(self):
        saturday = date(2026, 11, 21)
        state = StreakState(current_streak=3, longest_streak=3, freeze_credits=0, settled_through=saturday)
        monday_0030_local = _utc("2026-11-22T21:30:00")           # Pazartesi 00:30 İstanbul
        sunday = compute_effective_date(monday_0030_local, ISTANBUL)
        assert sunday == date(2026, 11, 22) and sunday.weekday() == 6
        after_sunday = update_streak(state, sunday, pages_today_total=12).state
        assert after_sunday.current_streak == 4
        assert after_sunday.freeze_credits == 0                    # yeni hafta kredisi henüz gelmedi

    def test_monday_after_three_oclock_refills_freeze(self):
        sunday_state = StreakState(current_streak=4, longest_streak=4, freeze_credits=0,
                                   settled_through=date(2026, 11, 22))
        monday_0330_local = _utc("2026-11-23T00:30:00")           # Pazartesi 03:30 İstanbul
        monday = compute_effective_date(monday_0330_local, ISTANBUL)
        assert monday == date(2026, 11, 23) and monday.weekday() == 0
        update = update_streak(sunday_state, monday, pages_today_total=12)
        assert update.state.current_streak == 5
        assert update.state.freeze_credits == 1

    def test_exactly_ten_pages_qualifies_and_nine_does_not(self):
        qualifies = update_streak(StreakState(), MONDAY, pages_today_total=10)
        misses = update_streak(StreakState(), MONDAY, pages_today_total=9)
        assert qualifies.is_extended and not misses.is_extended
