"""
BookReads Streak Motoru Testleri
Tek günlük kurallar, haftalık yenileme ve backend'in "kaçırılan günleri yeniden oynatma"
(settle_until) yönteminin simülatörün gün gün işlemesiyle eşdeğerliği.
"""
import random
from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.gamification.streak_engine import (
    StreakAction,
    StreakState,
    available_freeze_credits,
    compute_effective_date,
    process_day,
    settle_until,
    update_streak,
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


class TestDayActions:
    """Roadmap'teki dört eylem: Arttır, Koru, Dondur, Sıfırla."""

    def test_qualified_day_is_increase(self):
        o = process_day(StreakState(), MONDAY, True)
        assert o.action is StreakAction.INCREASE and o.day == MONDAY

    def test_unqualified_day_without_streak_is_keep(self):
        o = process_day(StreakState(), MONDAY + timedelta(days=1), False)
        assert o.action is StreakAction.KEEP

    def test_unqualified_day_with_streak_and_freeze_is_freeze(self):
        s = StreakState(current_streak=3, longest_streak=3, freeze_credits=1, settled_through=MONDAY)
        o = process_day(s, MONDAY + timedelta(days=1), False)
        assert o.action is StreakAction.FREEZE

    def test_unqualified_day_with_streak_and_no_freeze_is_reset(self):
        s = StreakState(current_streak=3, longest_streak=3, freeze_credits=0, settled_through=MONDAY)
        o = process_day(s, MONDAY + timedelta(days=1), False)
        assert o.action is StreakAction.RESET


class TestUpdateStreak:
    TUESDAY = MONDAY + timedelta(days=1)

    def test_first_qualifying_read_extends_streak(self):
        u = update_streak(StreakState(), self.TUESDAY, pages_today_total=10)
        assert u.is_extended and u.today_action is StreakAction.INCREASE
        assert u.state.current_streak == 1
        assert u.state.settled_through == self.TUESDAY

    def test_second_read_same_day_does_not_extend_again(self):
        first = update_streak(StreakState(), self.TUESDAY, pages_today_total=12)
        second = update_streak(first.state, self.TUESDAY, pages_today_total=40)
        assert not second.is_extended and second.today_action is StreakAction.KEEP
        assert second.state.current_streak == 1

    def test_under_threshold_keeps_state_untouched(self):
        u = update_streak(StreakState(), self.TUESDAY, pages_today_total=9)
        assert not u.is_extended and u.today_action is StreakAction.KEEP
        assert u.state.current_streak == 0 and u.state.settled_through is None

    def test_small_reads_add_up_to_qualify(self):
        """5 + 5 sayfa: ikinci okumada günün toplamı 10'a ulaşınca streak artar."""
        a = update_streak(StreakState(), self.TUESDAY, pages_today_total=5)
        b = update_streak(a.state, self.TUESDAY, pages_today_total=10)
        assert not a.is_extended and b.is_extended

    def test_missed_day_with_freeze_keeps_streak(self):
        s = StreakState(current_streak=3, longest_streak=3, freeze_credits=1, settled_through=MONDAY)
        wednesday = MONDAY + timedelta(days=2)
        u = update_streak(s, wednesday, pages_today_total=20)
        assert u.freeze_days == (self.TUESDAY,) and u.reset_days == ()
        assert u.state.current_streak == 4 and u.is_extended

    def test_missed_day_without_freeze_drops_streak_to_one(self):
        """Hak yoksa seri sıfırlanır; bugünkü okuma seriyi 1'den başlatır."""
        s = StreakState(current_streak=5, longest_streak=5, freeze_credits=0, settled_through=self.TUESDAY)
        thursday = MONDAY + timedelta(days=3)
        u = update_streak(s, thursday, pages_today_total=15)
        wednesday = MONDAY + timedelta(days=2)
        assert u.reset_days == (wednesday,) and u.freeze_days == ()
        assert u.state.current_streak == 1
        assert u.state.longest_streak == 5

    def test_long_absence_resets_once(self):
        s = StreakState(current_streak=9, longest_streak=9, freeze_credits=1, settled_through=MONDAY)
        u = update_streak(s, MONDAY + timedelta(days=20), pages_today_total=10)
        assert len(u.freeze_days) == 1 and len(u.reset_days) == 1
        assert u.state.current_streak == 1

    def test_past_date_raises(self):
        s = StreakState(settled_through=MONDAY)
        with pytest.raises(ValueError):
            update_streak(s, MONDAY - timedelta(days=1), pages_today_total=10)

    def test_negative_pages_raises(self):
        with pytest.raises(ValueError, match="negatif"):
            update_streak(StreakState(), MONDAY, pages_today_total=-1)

    def test_custom_threshold(self):
        u = update_streak(StreakState(), self.TUESDAY, pages_today_total=5, min_pages=5)
        assert u.is_extended

    @pytest.mark.parametrize("seed", range(20))
    def test_update_streak_matches_eager_processing(self, seed):
        """Okuma günlerinde update_streak çağırmak, her günü işlemekle aynı sonucu verir."""
        rng = random.Random(500 + seed)
        start = date(2026, 1, 1)
        flags = [rng.random() < 0.5 for _ in range(80)]
        eager, _ = _run(StreakState(), flags, start)
        state = StreakState()
        for i, q in enumerate(flags):
            if q:
                state = update_streak(state, start + timedelta(days=i), pages_today_total=10).state
        state, _ = settle_until(state, start + timedelta(days=len(flags)))
        assert (state.current_streak, state.longest_streak, state.freeze_credits) == \
               (eager.current_streak, eager.longest_streak, eager.freeze_credits)


class TestAvailableFreezeCredits:
    def test_monday_not_yet_processed_shows_replenished_credit(self):
        sunday = MONDAY - timedelta(days=1)
        s = StreakState(current_streak=2, longest_streak=2, freeze_credits=0, settled_through=sunday)
        assert available_freeze_credits(s, MONDAY) == 1

    def test_non_monday_uses_stored_credits(self):
        tuesday = MONDAY + timedelta(days=1)
        s = StreakState(current_streak=2, longest_streak=2, freeze_credits=0, settled_through=MONDAY)
        assert available_freeze_credits(s, tuesday) == 0

    def test_monday_already_processed_uses_stored_credits(self):
        s = StreakState(current_streak=2, longest_streak=2, freeze_credits=0, settled_through=MONDAY)
        assert available_freeze_credits(s, MONDAY) == 0

    def test_update_streak_reports_available_credits(self):
        sunday = MONDAY - timedelta(days=1)
        s = StreakState(current_streak=2, longest_streak=2, freeze_credits=0, settled_through=sunday)
        assert update_streak(s, MONDAY, pages_today_total=3).freeze_credits_available == 1


def _utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class TestComputeEffectiveDate:
    IST = "Europe/Istanbul"

    def test_23_59_and_00_01_belong_to_the_same_streak_day(self):
        before_midnight = compute_effective_date(_utc("2026-11-20T20:59:00"), self.IST)   # 23:59 İstanbul
        after_midnight = compute_effective_date(_utc("2026-11-20T21:01:00"), self.IST)    # 00:01 İstanbul
        assert before_midnight == after_midnight == date(2026, 11, 20)

    def test_night_owl_cutoff_at_0259_and_0300(self):
        assert compute_effective_date(_utc("2026-11-20T23:59:00"), self.IST) == date(2026, 11, 20)  # 02:59
        assert compute_effective_date(_utc("2026-11-21T00:00:00"), self.IST) == date(2026, 11, 21)  # 03:00

    def test_same_instant_differs_between_utc_and_utc_plus_3(self):
        instant = _utc("2026-11-21T01:00:00")
        assert compute_effective_date(instant, self.IST) == date(2026, 11, 21)   # 04:00 İstanbul
        assert compute_effective_date(instant, "UTC") == date(2026, 11, 20)      # 01:00 UTC -> dün

    def test_year_end_rollover(self):
        assert compute_effective_date(_utc("2026-12-31T22:00:00"), self.IST) == date(2026, 12, 31)  # 01:00 1 Ocak
        assert compute_effective_date(_utc("2027-01-01T00:30:00"), self.IST) == date(2027, 1, 1)    # 03:30

    def test_leap_year_february_29(self):
        assert compute_effective_date(_utc("2028-02-29T22:30:00"), self.IST) == date(2028, 2, 29)   # 01:30 1 Mart
        assert compute_effective_date(_utc("2028-03-01T01:30:00"), self.IST) == date(2028, 3, 1)    # 04:30

    def test_non_leap_year_february_28(self):
        assert compute_effective_date(_utc("2027-02-28T22:30:00"), self.IST) == date(2027, 2, 28)   # 01:30 1 Mart

    def test_monday_after_midnight_counts_as_sunday(self):
        monday_0130_local = _utc("2026-11-22T22:30:00")
        effective = compute_effective_date(monday_0130_local, self.IST)
        assert effective == date(2026, 11, 22) and effective.weekday() == 6   # Pazar

    def test_never_goes_backward(self):
        later = date(2026, 11, 25)
        assert compute_effective_date(_utc("2026-11-20T12:00:00"), self.IST, later) == later

    def test_custom_cutoff_hour_zero_disables_night_owl(self):
        assert compute_effective_date(_utc("2026-11-20T21:30:00"), self.IST, cutoff_hour=0) == date(2026, 11, 21)

    def test_accepts_aware_datetime_in_other_zone(self):
        istanbul = timezone(timedelta(hours=3))
        local_input = datetime(2026, 11, 21, 0, 30, tzinfo=istanbul)
        assert compute_effective_date(local_input, self.IST) == date(2026, 11, 20)

    def test_naive_datetime_raises(self):
        with pytest.raises(ValueError, match="aware"):
            compute_effective_date(datetime(2026, 11, 20, 12, 0), self.IST)

    @pytest.mark.parametrize("bad_zone", ["Mars/Olympus", "", "../etc/passwd"])
    def test_invalid_timezone_raises(self, bad_zone):
        with pytest.raises(ValueError, match="Geçersiz saat dilimi"):
            compute_effective_date(_utc("2026-11-20T12:00:00"), bad_zone)

    def test_reads_at_23_59_and_00_01_extend_streak_only_once(self):
        first = compute_effective_date(_utc("2026-11-20T20:59:00"), self.IST)
        second = compute_effective_date(_utc("2026-11-20T21:01:00"), self.IST)
        a = update_streak(StreakState(), first, pages_today_total=12)
        b = update_streak(a.state, second, pages_today_total=30)
        assert a.is_extended and not b.is_extended
        assert b.state.current_streak == 1


class TestCalendarTransitions:
    """Şartname Bölüm 6: yıl sonu ve artık yıl geçişlerinde seri kesintisiz işler."""

    def test_streak_continues_across_new_year(self):
        state, out = _run(StreakState(), [True, True, True], date(2026, 12, 30))
        assert state.current_streak == 3
        assert state.settled_through == date(2027, 1, 1)
        assert not any(o.freeze_used for o in out)

    def test_streak_continues_across_leap_day(self):
        state, _ = _run(StreakState(), [True, True, True], date(2028, 2, 28))
        assert state.settled_through == date(2028, 3, 1)
        assert state.current_streak == 3

    def test_common_year_goes_from_feb_28_to_mar_1(self):
        state, _ = _run(StreakState(), [True, True], date(2027, 2, 28))
        assert state.settled_through == date(2027, 3, 1)
        assert state.current_streak == 2

    def test_skipping_leap_day_is_a_missed_day(self):
        state = process_day(StreakState(), date(2028, 2, 28), True).state
        settled, outcomes = settle_until(state, date(2028, 3, 1))
        assert [o.day for o in outcomes] == [date(2028, 2, 29)]
        assert outcomes[0].action is StreakAction.FREEZE

    def test_feb_28_to_mar_1_is_not_consecutive_in_a_leap_year(self):
        state = process_day(StreakState(), date(2028, 2, 28), True).state
        with pytest.raises(ValueError, match="sırayla"):
            process_day(state, date(2028, 3, 1), True)

    def test_freeze_replenishes_on_monday_across_year_boundary(self):
        monday = date(2027, 1, 4)
        assert monday.weekday() == 0
        s = StreakState(current_streak=3, longest_streak=3, freeze_credits=0,
                        settled_through=monday - timedelta(days=1))
        o = process_day(s, monday, False)
        assert o.freeze_used and o.state.current_streak == 3


class TestFirstReadAndWeekBoundary:
    def test_first_read_with_enough_pages_starts_streak_at_one(self):
        u = update_streak(StreakState(), date(2026, 11, 20), pages_today_total=10)
        assert u.state.current_streak == 1

    def test_first_read_below_threshold_does_not_start_streak(self):
        u = update_streak(StreakState(), date(2026, 11, 20), pages_today_total=9)
        assert u.state.current_streak == 0

    def test_day_below_threshold_counts_as_missed_day(self):
        s = StreakState(current_streak=4, longest_streak=4, freeze_credits=0,
                        settled_through=date(2026, 11, 24))   # Salı
        settled, outcomes = settle_until(s, date(2026, 11, 26))  # Çarşamba 5 sayfa okundu, bugün Perşembe
        assert outcomes[0].action is StreakAction.RESET

    def test_two_misses_in_the_same_week_break_the_streak(self):
        # Salı okundu (freeze kredisi 1); Çarşamba kaçırıldı -> freeze; Perşembe kaçırıldı -> seri bozulur
        s = StreakState(current_streak=5, longest_streak=5, freeze_credits=1,
                        settled_through=date(2026, 11, 24))
        _, outcomes = settle_until(s, date(2026, 11, 27))
        assert [o.action for o in outcomes] == [StreakAction.FREEZE, StreakAction.RESET]

    def test_two_misses_across_sunday_monday_boundary_are_both_saved(self):
        """Bilinen davranış: Pazar ve Pazartesi farklı haftaların kredisini kullanır."""
        saturday = date(2026, 11, 21)
        s = StreakState(current_streak=5, longest_streak=5, freeze_credits=1, settled_through=saturday)
        _, outcomes = settle_until(s, date(2026, 11, 25))   # Pazar, Pazartesi, Salı kaçırıldı
        assert [o.action for o in outcomes] == [
            StreakAction.FREEZE, StreakAction.FREEZE, StreakAction.RESET]
