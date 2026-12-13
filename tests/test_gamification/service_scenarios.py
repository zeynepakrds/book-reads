"""
Servis senaryoları: aynı testler her depo türünde (bellek içi, SQL) çalışır.

`ServiceScenarios` bir test dosyası değildir; alt sınıflar `env_factory` verip `Test` ile başlayan
bir sınıf olarak tanımlanır:

    class TestServiceOnMemory(ServiceScenarios):
        env_factory = MemoryEnv
"""
import threading
from datetime import date

import pytest

from app.services.gamification import (
    BookAlreadyCompletedError,
    BookNotFoundError,
    IdempotencyConflictError,
    InvalidRequestError,
    PagesExceedBookLengthError,
    ReadingLogCommand,
    UserNotFoundError,
)
from support import BOOK_1, BOOK_2, USER_1, USER_2, key, new_uuid, strip_ids

TX_STEPS_AFTER_LOCK = [
    "find_event", "get_book", "is_book_completed", "sum_book_pages", "get_last_effective_date",
    "get_daily_progress", "insert_book_completion", "save_daily_progress", "add_streak_events",
    "save_user_state", "insert_event",
]


class ServiceScenarios:
    """Her depo türünde geçmesi gereken servis davranışları."""

    env_factory = None

    def make_env(self):
        return self.env_factory()

    # ─── temel akış ───────────────────────────────────────────────
    def test_contract_example_is_reproduced_exactly(self):
        """docs/04 örneği: seri 7, 35 sayfa, hedef 20 → 53 XP, toplam 1.450, Level 4, %78,57, seri 8."""
        with self.make_env() as env:
            env.seed_user(total_xp=1397, current_streak=7, longest_streak=14,
                          streak_settled_through=date(2026, 11, 19), daily_target_pages=20)
            env.seed_book(BOOK_1, 500)
            outcome = env.read(35)
            body = outcome.body
            assert outcome.replayed is False
            assert body["effective_date"] == "2026-11-20"
            assert (body["earned_xp"], body["new_streak"], body["leveled_up"]) == (53, 8, False)
            assert (body["current_level"], body["xp_to_next_level"], body["is_streak_extended"]) == (4, 150, True)
            assert body["xp_summary"] == {
                "base_xp": 35, "target_bonus_xp": 15, "streak_multiplier_xp": 3,
                "book_completion_xp": 0, "total_earned_xp": 53}
            state = body["gamification_state"]
            assert (state["total_xp"], state["level_progress_pct"], state["current_streak"]) == (1450, 78.57, 8)
            assert (state["longest_streak"], state["remaining_freeze_credits"]) == (14, 1)
            assert state["freeze_days_consumed"] == []
            assert body["book"] == {"book_id": BOOK_1, "completed": False}

            saved = env.user_state()
            assert (saved.total_xp, saved.current_level, saved.current_streak) == (1450, 4, 8)
            assert saved.streak_settled_through == date(2026, 11, 20)
            assert env.event_count() == 1

    def test_second_reading_on_the_same_day_adds_no_second_bonus_or_streak(self):
        with self.make_env() as env:
            env.seed_user(total_xp=1397, current_streak=7, longest_streak=14,
                          streak_settled_through=date(2026, 11, 19))
            env.seed_book(BOOK_1, 500)
            env.read(35)
            second = env.read(10).body
            assert second["xp_summary"]["target_bonus_xp"] == 0
            assert second["xp_summary"]["streak_multiplier_xp"] == 1      # 45*10//100 - 35*10//100
            assert second["earned_xp"] == 11
            assert second["is_streak_extended"] is False and second["new_streak"] == 8

    def test_splitting_the_day_into_many_requests_gives_the_same_total_xp(self):
        with self.make_env() as single, self.make_env() as split:
            for env in (single, split):
                env.seed_user()
                env.seed_book(BOOK_1, 1000)
            single.read(35)
            for _ in range(35):
                split.read(1)
            assert single.user_state().total_xp == split.user_state().total_xp == 50
            assert single.user_state().current_streak == split.user_state().current_streak == 1
            assert split.event_count() == 35

    def test_streak_bonus_tier_is_decided_by_the_streak_at_the_start_of_the_day(self):
        """Seri 5 iken ilk okuma seriyi 6 yapar; aynı günün ikinci okuması hâlâ %0 bonus alır (7. gün değil)."""
        with self.make_env() as env:
            env.seed_user(current_streak=5, longest_streak=5, streak_settled_through=date(2026, 11, 19))
            env.seed_book()
            first = env.read(10).body
            second = env.read(10).body
            assert first["new_streak"] == second["new_streak"] == 6
            assert first["xp_summary"]["streak_multiplier_xp"] == second["xp_summary"]["streak_multiplier_xp"] == 0

    def test_daily_cap_applies_across_requests(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 3000)
            env.read(300)
            env.read(300)
            assert env.user_state().total_xp == 215      # 200 taban tavanı + 15 hedef bonusu

    def test_two_users_do_not_interfere(self):
        with self.make_env() as env:
            for user in (USER_1, USER_2):
                env.seed_user(user)
            env.seed_book(BOOK_1, 1000)
            env.read(30, user=USER_1)
            env.read(10, user=USER_2)
            assert env.user_state(USER_1).total_xp == 45
            assert env.user_state(USER_2).total_xp == 10
            assert env.event_count(USER_1) == env.event_count(USER_2) == 1

    def test_daily_target_snapshot_is_fixed_for_the_day(self):
        with self.make_env() as env:
            env.seed_user(daily_target_pages=30)
            env.seed_book(BOOK_1, 1000)
            env.read(10)
            env.update_user(USER_1, daily_target_pages=15)
            # canlı hedef (15) kullanılsaydı 20 sayfada bonus verilirdi; bugünkü hedef 30 kaldı
            assert env.read(10).body["xp_summary"]["target_bonus_xp"] == 0
            env.clock.advance(days=1)
            assert env.read(16).body["xp_summary"]["target_bonus_xp"] == 15   # yeni hedef ertesi gün

    def test_given_reading_log_id_is_used_as_event_id(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            log_id = new_uuid()
            assert env.read(12, reading_log_id=log_id).body["reading_log_id"] == log_id

    # ─── idempotency ──────────────────────────────────────────────
    def test_replay_returns_the_same_body_and_adds_nothing(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            first = env.read(35, idempotency_key=key(7))
            before = env.snapshot()
            again = env.read(35, idempotency_key=key(7))
            assert again.replayed is True and first.replayed is False
            assert again.body == first.body
            assert env.snapshot() == before and env.event_count() == 1

    def test_same_key_with_another_payload_conflicts(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1)
            env.seed_book(BOOK_2)
            env.read(10, idempotency_key=key(1))
            with pytest.raises(IdempotencyConflictError):
                env.read(20, idempotency_key=key(1))
            with pytest.raises(IdempotencyConflictError):
                env.read(10, book=BOOK_2, idempotency_key=key(1))
            assert env.event_count() == 1

    def test_concurrent_replays_of_one_key_apply_once(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            outcomes = self._run_threads(env, [(35, key(99))] * 6)
            assert sorted(o.replayed for o in outcomes) == [False] + [True] * 5
            bodies = [strip_ids(o.body) for o in outcomes]
            assert all(body == bodies[0] for body in bodies)
            assert env.user_state().total_xp == 50 and env.event_count() == 1

    # ─── kitap ────────────────────────────────────────────────────
    def test_finishing_a_book_awards_the_bonus_once_and_blocks_more_logs(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 100)
            first = env.read(60).body
            last = env.read(40).body
            assert first["book"]["completed"] is False and last["book"]["completed"] is True
            assert last["xp_summary"]["book_completion_xp"] == 20       # 100 * 20 // 100
            assert env.user_state().total_xp == 135                     # 100 taban + 15 hedef + 20 kitap
            assert env.completed_books() == [BOOK_1]
            with pytest.raises(BookAlreadyCompletedError):
                env.read(1)

    def test_pages_beyond_the_book_are_rejected_and_nothing_changes(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 50)
            env.read(40)
            before = env.snapshot()
            with pytest.raises(PagesExceedBookLengthError):
                env.read(20)
            assert env.snapshot() == before

    def test_unknown_book_and_unknown_user(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            with pytest.raises(BookNotFoundError):
                env.read(10, book=new_uuid())
            with pytest.raises(UserNotFoundError):
                env.read(10, user=new_uuid())

    # ─── seviye, streak ve zaman ──────────────────────────────────
    def test_level_up_is_reported(self):
        with self.make_env() as env:
            env.seed_user(total_xp=95)
            env.seed_book()
            body = env.read(10).body
            assert body["leveled_up"] is True and body["current_level"] == 2
            assert body["gamification_state"]["levels_gained"] == 1
            assert body["xp_to_next_level"] == 295                       # 400 - 105

    def test_missed_day_uses_the_freeze_and_is_recorded(self):
        with self.make_env() as env:
            env.seed_user(current_streak=5, longest_streak=5, freeze_credits=1,
                          streak_settled_through=date(2026, 11, 18))
            env.seed_book()
            state = env.read(20).body["gamification_state"]
            assert state["freeze_days_consumed"] == ["2026-11-19"]
            assert (state["current_streak"], state["remaining_freeze_credits"]) == (6, 0)
            assert env.streak_events() == [("2026-11-19", "freeze")]

    def test_missed_days_without_a_freeze_reset_the_streak(self):
        with self.make_env() as env:
            env.seed_user(current_streak=5, longest_streak=5, freeze_credits=1,
                          streak_settled_through=date(2026, 11, 17))
            env.seed_book()
            body = env.read(20).body
            assert body["new_streak"] == 1 and body["gamification_state"]["longest_streak"] == 5
            assert env.streak_events() == [("2026-11-18", "freeze"), ("2026-11-19", "break")]

    def test_night_owl_reading_belongs_to_the_previous_day(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            env.clock.set("2026-11-20T22:30:00+00:00")                   # İstanbul 01:30, 21 Kasım
            assert env.read(12).body["effective_date"] == "2026-11-20"

    def test_changing_the_timezone_cannot_win_the_same_day_again(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            env.clock.set("2026-11-21T01:00:00+00:00")                   # İstanbul 04:00, 21 Kasım
            assert env.read(10).body["effective_date"] == "2026-11-21"
            env.update_user(USER_1, timezone="America/New_York")         # aynı an: New York'ta 20 Kasım
            assert env.read(10).body["effective_date"] == "2026-11-21"

    # ─── atomiklik ────────────────────────────────────────────────
    def test_a_failure_in_any_step_rolls_everything_back(self):
        for step in TX_STEPS_AFTER_LOCK:
            with self.make_env() as env:
                env.seed_user(current_streak=3, longest_streak=3, freeze_credits=1,
                              streak_settled_through=date(2026, 11, 17))
                env.seed_book(BOOK_1, 35)                                # 35 sayfa kitabı bitirir
                before = env.snapshot()
                with pytest.raises(RuntimeError):
                    env.read(35, service=env.failing_service(step))
                assert env.snapshot() == before, f"{step} sonrası geri alma başarısız"

    def test_invalid_commands_are_rejected_before_touching_the_store(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            before = env.snapshot()
            for pages in (0, -5, 1001, True, "5", 2.5, None):
                with pytest.raises(InvalidRequestError):
                    env.read(pages)
            for bad in ({"user_id": "x"}, {"book_id": "x"}, {"idempotency_key": "x"}):
                command = dict(user_id=USER_1, book_id=BOOK_1, pages_read=10, idempotency_key=key(5))
                command.update(bad)
                with pytest.raises(InvalidRequestError):
                    env.service.record_reading(ReadingLogCommand(**command))
            assert env.snapshot() == before

    # ─── eşzamanlılık ─────────────────────────────────────────────
    def test_concurrent_requests_are_each_applied_exactly_once(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 1000)
            outcomes = self._run_threads(env, [(10, key(n)) for n in range(1, 9)])
            assert all(o.replayed is False for o in outcomes)
            # 8 × 10 sayfa = 80 sayfa: 80 taban + 15 hedef; streak % 0
            assert env.user_state().total_xp == 95
            assert env.event_count() == 8
            assert sum(1 for o in outcomes if o.body["is_streak_extended"]) == 1
            assert sum(o.body["xp_summary"]["target_bonus_xp"] for o in outcomes) == 15
            assert sum(o.body["earned_xp"] for o in outcomes) == 95

    @staticmethod
    def _run_threads(env, requests):
        results, errors = [], []
        guard = threading.Lock()

        def worker(pages, idempotency_key):
            try:
                outcome = env.read(pages, idempotency_key=idempotency_key)
                with guard:
                    results.append(outcome)
            except BaseException as exc:   # noqa: BLE001 — testte hataları ana iş parçacığına taşır
                with guard:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=request) for request in requests]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert not errors, errors
        return results
