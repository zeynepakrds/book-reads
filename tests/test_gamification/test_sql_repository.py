"""
Hafta 5 — SQL deposu (`sql_repository.py`) testleri
Yapılandırma, PostgreSQL lehçesi çevirisi (sahte bağlantı), veritabanı kısıtları ve rollback.
"""
import sqlite3
from datetime import date, datetime
from uuid import UUID

import pytest

from app.services.gamification import (
    GamificationService,
    ReadingEvent,
    UserNotFoundError,
)
from app.services.gamification.sql_repository import SqlGamificationRepository, SqlNames, _date, _text
from support import BOOK_1, USER_1, USER_2, key
from support_sql import SQLITE_DDL, SqlEnv, connect_sqlite


class TestConfiguration:
    def test_unknown_dialect_is_rejected(self):
        with pytest.raises(ValueError, match="dialect"):
            SqlGamificationRepository(lambda: None, dialect="mysql")

    @pytest.mark.parametrize("bad", ["users; DROP TABLE x", "1users", "", "a b", "user-table"])
    def test_unsafe_identifiers_are_rejected(self, bad):
        with pytest.raises(ValueError, match="tanımlayıcı"):
            SqlNames(users_table=bad)
        with pytest.raises(ValueError, match="tanımlayıcı"):
            SqlNames(books_pages=bad)

    def test_custom_user_and_book_table_names_work_end_to_end(self, tmp_path):
        path = str(tmp_path / "custom.db")
        connection = sqlite3.connect(path, isolation_level=None)          # yabancı anahtar denetimi kapalı
        connection.executescript(SQLITE_DDL)
        connection.executescript(
            "CREATE TABLE members (member_id TEXT PRIMARY KEY);"
            "CREATE TABLE catalog (book_uuid TEXT PRIMARY KEY, total_pages INTEGER NOT NULL);")
        connection.execute("INSERT INTO members VALUES (?)", (USER_1,))
        connection.execute("INSERT INTO catalog VALUES (?, ?)", (BOOK_1, 300))
        connection.close()
        names = SqlNames(users_table="members", users_id="member_id",
                         books_table="catalog", books_id="book_uuid", books_pages="total_pages")
        repo = SqlGamificationRepository(lambda: sqlite3.connect(path, isolation_level=None), "sqlite", names)
        service = GamificationService(repo, clock=lambda: datetime.fromisoformat("2026-11-20T18:45:00+00:00"))
        from app.services.gamification import ReadingLogCommand
        body = service.record_reading(ReadingLogCommand(USER_1, BOOK_1, 25, key(1))).body
        assert body["earned_xp"] == 40 and body["book"]["completed"] is False


class TestValueConversion:
    def test_dates_are_read_from_postgres_objects_and_sqlite_text(self):
        assert _date(None) is None
        assert _date(date(2026, 11, 20)) == date(2026, 11, 20)
        assert _date(datetime(2026, 11, 20, 23, 59)) == date(2026, 11, 20)
        assert _date("2026-11-20") == date(2026, 11, 20)
        assert _date("2026-11-20 10:00:00") == date(2026, 11, 20)

    def test_uuid_objects_become_lowercase_text(self):
        assert _text(None) is None
        assert _text(UUID(USER_1)) == USER_1
        assert _text(USER_1.upper()) == USER_1


class FakeCursor:
    def __init__(self, log, rows):
        self._log, self._rows, self.rowcount = log, rows, 1

    def execute(self, sql, params=()):
        self._log.append((sql, params))
        self._current = self._rows(sql)

    def fetchone(self):
        return self._current


class FakeConnection:
    """PostgreSQL bağlantısını taklit eden DB-API nesnesi: yürütülen SQL'i kaydeder."""

    def __init__(self):
        self.log, self.committed, self.rolled_back, self.closed = [], 0, 0, 0

    def cursor(self):
        return FakeCursor(self.log, self._answer)

    @staticmethod
    def _answer(sql):
        if "FROM users" in sql:
            return (1,)
        if "FROM user_gamification" in sql:
            return (USER_1, "Europe/Istanbul", 20, 0, 1, 100, 0.0, 0, 0, 1, None)
        return None

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed += 1


class TestPostgresDialect:
    def run_transaction(self, fail=False):
        connection = FakeConnection()
        repo = SqlGamificationRepository(lambda: connection, dialect="postgresql")
        event = ReadingEvent(id=key(1), user_id=USER_1, book_id=BOOK_1, idempotency_key=key(2),
                             effective_date=date(2026, 11, 20), pages_read=10, base_xp=10, target_bonus_xp=0,
                             streak_multiplier_xp=0, book_completion_xp=0, total_earned_xp=10,
                             is_streak_extended=True, response={"ok": True})
        try:
            with repo.transaction() as tx:
                tx.lock_user_state(USER_1)
                tx.insert_event(event)
                tx.insert_book_completion(USER_1, BOOK_1, 100, 20)
                if fail:
                    raise RuntimeError("boom")
        except RuntimeError:
            pass
        return connection

    def test_placeholders_are_translated_and_the_user_row_is_locked(self):
        connection = self.run_transaction()
        statements = [sql for sql, _ in connection.log]
        assert all("?" not in sql for sql in statements)
        assert any("%s" in sql for sql in statements)
        lock = [sql for sql in statements if "FROM user_gamification" in sql][0]
        assert lock.endswith("FOR UPDATE")

    def test_json_snapshot_is_cast_to_jsonb_and_no_sqlite_begin_is_issued(self):
        connection = self.run_transaction()
        statements = [sql for sql, _ in connection.log]
        assert any("CAST(%s AS JSONB)" in sql for sql in statements)
        assert not any(sql.upper().startswith("BEGIN") for sql in statements)

    def test_commit_and_close_on_success(self):
        connection = self.run_transaction()
        assert (connection.committed, connection.rolled_back, connection.closed) == (1, 0, 1)

    def test_rollback_and_close_on_failure(self):
        connection = self.run_transaction(fail=True)
        assert (connection.committed, connection.rolled_back, connection.closed) == (0, 1, 1)


class TestDatabaseConstraints:
    def test_missing_user_raises_and_creates_no_row(self):
        with SqlEnv() as env:
            with pytest.raises(UserNotFoundError):
                with env.repo.transaction() as tx:
                    tx.lock_user_state(USER_2)
            assert env.query("SELECT COUNT(*) FROM user_gamification")[0][0] == 0

    def test_user_row_is_created_with_database_defaults(self):
        with SqlEnv() as env:
            env.execute("INSERT INTO users (id) VALUES (?)", (USER_1,))
            state = env.user_state()
            assert (state.timezone, state.daily_target_pages, state.total_xp) == ("Europe/Istanbul", 20, 0)
            assert (state.current_level, state.freeze_credits, state.streak_settled_through) == (1, 1, None)

    def test_idempotency_key_is_unique_per_user_in_the_database(self):
        with SqlEnv() as env:
            env.seed_user()
            env.seed_book()
            env.read(10, idempotency_key=key(1))
            row = env.query("SELECT * FROM gamification_reading_events")[0]
            columns = [c[1] for c in env.query("PRAGMA table_info(gamification_reading_events)")]
            duplicate = dict(zip(columns, row))
            duplicate["id"] = key(77)
            placeholders = ", ".join("?" for _ in columns)
            with pytest.raises(sqlite3.IntegrityError):
                env.execute(f"INSERT INTO gamification_reading_events ({', '.join(columns)}) VALUES ({placeholders})",
                            tuple(duplicate[c] for c in columns))

    def test_book_completion_is_unique_and_reports_whether_a_row_was_added(self):
        with SqlEnv() as env:
            env.seed_user()
            env.seed_book(pages=100)
            with env.repo.transaction() as tx:
                assert tx.insert_book_completion(USER_1, BOOK_1, 100, 20) is True
                assert tx.insert_book_completion(USER_1, BOOK_1, 100, 20) is False
            assert env.query("SELECT COUNT(*) FROM user_completed_books")[0][0] == 1

    def test_check_constraints_reject_invalid_state(self):
        with SqlEnv() as env:
            env.seed_user()
            for column, value in (("freeze_credits", 2), ("total_xp", -1), ("daily_target_pages", 0),
                                  ("level_progress_pct", 100.5)):
                with pytest.raises(sqlite3.IntegrityError):
                    env.execute(f"UPDATE user_gamification SET {column} = ? WHERE user_id = ?", (value, USER_1))

    def test_foreign_keys_protect_the_progress_tables(self):
        with SqlEnv() as env:
            with pytest.raises(sqlite3.IntegrityError):
                env.execute("INSERT INTO streak_events (user_id, event_date, event_type) VALUES (?, ?, ?)",
                            (USER_2, "2026-11-20", "freeze"))

    def test_streak_event_type_is_restricted(self):
        with SqlEnv() as env:
            env.seed_user()
            with pytest.raises(sqlite3.IntegrityError):
                env.execute("INSERT INTO streak_events (user_id, event_date, event_type) VALUES (?, ?, ?)",
                            (USER_1, "2026-11-20", "other"))

    def test_saving_progress_again_keeps_the_first_snapshot_values(self):
        from app.services.gamification import DailyProgressRecord
        with SqlEnv() as env:
            env.seed_user()
            first = DailyProgressRecord(USER_1, date(2026, 11, 20), 30, 4, pages_total=10)
            later = DailyProgressRecord(USER_1, date(2026, 11, 20), 5, 9, pages_total=25, qualified=True)
            with env.repo.transaction() as tx:
                tx.save_daily_progress(first)
                tx.save_daily_progress(later)
                stored = tx.get_daily_progress(USER_1, date(2026, 11, 20))
            assert (stored.daily_target_snapshot, stored.streak_before) == (30, 4)
            assert (stored.pages_total, stored.qualified) == (25, True)

    def test_streak_events_are_recorded_once_per_day(self):
        with SqlEnv() as env:
            env.seed_user()
            with env.repo.transaction() as tx:
                tx.add_streak_events(USER_1, [date(2026, 11, 18)], [date(2026, 11, 19)])
                tx.add_streak_events(USER_1, [date(2026, 11, 18)], [])
            assert env.streak_events() == [("2026-11-18", "freeze"), ("2026-11-19", "break")]

    def test_rolled_back_transaction_leaves_the_database_untouched(self):
        with SqlEnv() as env:
            env.seed_user(total_xp=10)
            before = env.snapshot()
            with pytest.raises(RuntimeError):
                with env.repo.transaction() as tx:
                    state = tx.lock_user_state(USER_1)
                    tx.save_user_state(state.__class__(**{**state.__dict__, "total_xp": 999}))
                    raise RuntimeError("boom")
            assert env.snapshot() == before and env.user_state().total_xp == 10

    def test_response_snapshot_round_trips_as_json(self):
        with SqlEnv() as env:
            env.seed_user()
            env.seed_book()
            body = env.read(25, idempotency_key=key(4)).body
            with env.repo.transaction() as tx:
                stored = tx.find_event(USER_1, key(4))
            assert stored.response == body and stored.pages_read == 25 and stored.effective_date == date(2026, 11, 20)

    def test_connect_helper_enforces_foreign_keys(self, tmp_path):
        connection = connect_sqlite(str(tmp_path / "fk.db"))
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        connection.close()

    def test_null_book_page_count_raises_invalid_request(self):
        from app.services.gamification import InvalidRequestError, ReadingLogCommand
        with SqlEnv() as env:
            env.seed_user()
            env.execute("INSERT INTO books (id, page_count) VALUES (?, NULL)", (BOOK_1,))
            with pytest.raises(InvalidRequestError, match="sayfa sayısı"):
                env.service.record_reading(ReadingLogCommand(USER_1, BOOK_1, 10, key(9)))
