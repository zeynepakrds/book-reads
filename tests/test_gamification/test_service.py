"""
Hafta 5 — Servis katmanı testleri
Aynı senaryolar bellek içi depoda çalışır (SQL deposu için bkz. test_service_sql.py), ayrıca saf
doğrulama fonksiyonları ve bellek deposunun kendi davranışı test edilir.
"""
from datetime import datetime, timezone

import pytest

from app.core.gamification.constants import MAX_PAGES_PER_REQUEST
from app.services.gamification import (
    GamificationService,
    InvalidRequestError,
    MemoryGamificationRepository,
    ReadingLogCommand,
    UserGamificationRecord,
    UserNotFoundError,
    canonical_uuid,
    validate_command,
)
from service_scenarios import ServiceScenarios
from support import BOOK_1, USER_1, MemoryEnv, key


class TestServiceOnMemory(ServiceScenarios):
    env_factory = MemoryEnv


class TestCommandValidation:
    def test_canonical_uuid_lowercases_and_validates(self):
        assert canonical_uuid("B4A8E321-72FC-4CB3-911B-9A8C1F9B3E10", "book_id") == BOOK_1
        for bad in ("", "abc", None, 12, "g4a8e321-72fc-4cb3-911b-9a8c1f9b3e10"):
            with pytest.raises(InvalidRequestError):
                canonical_uuid(bad, "book_id")

    def test_validate_command_normalizes_identifiers(self):
        command = ReadingLogCommand(USER_1.upper(), BOOK_1.upper(), 10, key(1).upper())
        cleaned = validate_command(command)
        assert (cleaned.user_id, cleaned.book_id, cleaned.idempotency_key) == (USER_1, BOOK_1, key(1))

    @pytest.mark.parametrize("pages", [1, 10, MAX_PAGES_PER_REQUEST])
    def test_page_limits_are_inclusive(self, pages):
        assert validate_command(ReadingLogCommand(USER_1, BOOK_1, pages, key(1))).pages_read == pages

    @pytest.mark.parametrize("pages", [0, -1, MAX_PAGES_PER_REQUEST + 1, True, False, "10", 1.0, None])
    def test_page_limits_reject_everything_else(self, pages):
        with pytest.raises(InvalidRequestError) as caught:
            validate_command(ReadingLogCommand(USER_1, BOOK_1, pages, key(1)))
        assert caught.value.field == "pages_read"

    def test_reading_log_id_must_be_a_uuid_when_given(self):
        with pytest.raises(InvalidRequestError):
            validate_command(ReadingLogCommand(USER_1, BOOK_1, 10, key(1), reading_log_id="nope"))


class TestServiceDefaults:
    def test_default_clock_and_id_factory_work(self):
        env = MemoryEnv()
        env.seed_user()
        env.seed_book()
        service = GamificationService(env.repo)       # gerçek saat ve gerçek UUID üreteci
        body = env.read(15, service=service).body
        assert datetime.fromisoformat(body["effective_date"]).year >= 2026
        assert len(body["reading_log_id"]) == 36

    def test_user_not_found_has_a_machine_readable_code(self):
        env = MemoryEnv()
        env.seed_book()
        with pytest.raises(UserNotFoundError) as caught:
            env.read(10)
        assert caught.value.code == "user_not_found" and caught.value.field == "user_id"


class TestMemoryRepository:
    def test_rollback_restores_data_even_for_non_exception_interrupts(self):
        repo = MemoryGamificationRepository()
        repo.add_user(USER_1, UserGamificationRecord(user_id=USER_1, total_xp=5))
        with pytest.raises(KeyboardInterrupt):
            with repo.transaction() as tx:
                tx.save_user_state(UserGamificationRecord(user_id=USER_1, total_xp=999))
                raise KeyboardInterrupt()
        assert repo.user_state(USER_1).total_xp == 5

    def test_user_row_is_created_lazily_with_defaults(self):
        repo = MemoryGamificationRepository()
        repo.add_user(USER_1)
        assert repo.user_state(USER_1) is None
        with repo.transaction() as tx:
            state = tx.lock_user_state(USER_1)
        assert (state.total_xp, state.current_level, state.freeze_credits) == (0, 1, 1)
        assert state.timezone == "Europe/Istanbul" and state.daily_target_pages == 20

    def test_snapshot_is_a_deep_copy(self):
        repo = MemoryGamificationRepository()
        repo.add_user(USER_1)
        repo.add_book(BOOK_1, 100)
        before = repo.snapshot()
        repo.add_book(BOOK_1, 200)
        assert before.books[BOOK_1] == 100 and repo.snapshot() != before

    def test_snapshot_fields_of_daily_progress_stay_fixed_on_update(self):
        env = MemoryEnv()
        env.seed_user(daily_target_pages=30)
        env.seed_book()
        env.read(10)
        env.update_user(USER_1, daily_target_pages=5)
        env.read(5)
        progress = env.repo.progress_for(USER_1, datetime(2026, 11, 20, tzinfo=timezone.utc).date())
        assert (progress.daily_target_snapshot, progress.pages_total) == (30, 15)

    def test_book_completion_insert_reports_whether_a_row_was_added(self):
        repo = MemoryGamificationRepository()
        repo.add_user(USER_1)
        with repo.transaction() as tx:
            assert tx.insert_book_completion(USER_1, BOOK_1, 100, 20) is True
            assert tx.insert_book_completion(USER_1, BOOK_1, 100, 20) is False
        assert repo.completed_book_ids(USER_1) == [BOOK_1]

    def test_saving_progress_again_keeps_the_first_snapshot_values(self):
        from datetime import date as day_type
        from app.services.gamification import DailyProgressRecord
        repo = MemoryGamificationRepository()
        repo.add_user(USER_1)
        first = DailyProgressRecord(USER_1, day_type(2026, 11, 20), 30, 4, pages_total=10)
        later = DailyProgressRecord(USER_1, day_type(2026, 11, 20), 5, 9, pages_total=25, qualified=True)
        with repo.transaction() as tx:
            tx.save_daily_progress(first)
            tx.save_daily_progress(later)
            stored = tx.get_daily_progress(USER_1, day_type(2026, 11, 20))
        assert (stored.daily_target_snapshot, stored.streak_before) == (30, 4)
        assert (stored.pages_total, stored.qualified) == (25, True)
