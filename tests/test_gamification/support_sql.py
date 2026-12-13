"""
Hafta 5 SQL test altyapısı: SQLite üzerinde gerçek SQL ile çalışan `SqlEnv`.

`SQLITE_DDL`, `db/migrations/005_gamification.sql` ile aynı tablo ve sütunları taşır (tür adları
SQLite'a uyarlanmıştır). İkisinin senkron kaldığı `test_sql_schema_sync.py` ile denetlenir.
"""
import json
import os
import shutil
import sqlite3
import tempfile
from dataclasses import fields as dataclass_fields
from datetime import date
from typing import Any, List, Tuple

from app.services.gamification import (
    GamificationService,
    UserGamificationRecord,
)
from app.services.gamification.sql_repository import SqlGamificationRepository
from support import BOOK_1, USER_1, Env, FailingRepository

SQLITE_DDL = """
CREATE TABLE users (id TEXT PRIMARY KEY);
CREATE TABLE books (id TEXT PRIMARY KEY, page_count INTEGER CHECK (page_count > 0));

CREATE TABLE user_gamification (
    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Istanbul',
    timezone_changed_at TEXT NULL,
    daily_target_pages INTEGER NOT NULL DEFAULT 20 CHECK (daily_target_pages BETWEEN 1 AND 500),
    total_xp INTEGER NOT NULL DEFAULT 0 CHECK (total_xp >= 0),
    current_level INTEGER NOT NULL DEFAULT 1 CHECK (current_level >= 1),
    xp_to_next_level INTEGER NOT NULL DEFAULT 100 CHECK (xp_to_next_level >= 0),
    level_progress_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.00 CHECK (level_progress_pct >= 0 AND level_progress_pct <= 100),
    current_streak INTEGER NOT NULL DEFAULT 0 CHECK (current_streak >= 0),
    longest_streak INTEGER NOT NULL DEFAULT 0 CHECK (longest_streak >= 0),
    freeze_credits INTEGER NOT NULL DEFAULT 1 CHECK (freeze_credits BETWEEN 0 AND 1),
    streak_settled_through TEXT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE user_daily_progress (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    effective_date TEXT NOT NULL,
    daily_target_snapshot INTEGER NOT NULL CHECK (daily_target_snapshot BETWEEN 1 AND 500),
    streak_before INTEGER NOT NULL CHECK (streak_before >= 0),
    pages_total INTEGER NOT NULL DEFAULT 0 CHECK (pages_total >= 0),
    qualified BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (user_id, effective_date)
);

CREATE TABLE streak_events (
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_date TEXT NOT NULL,
    event_type VARCHAR(10) NOT NULL CHECK (event_type IN ('freeze', 'break')),
    PRIMARY KEY (user_id, event_date)
);

CREATE TABLE gamification_reading_events (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id TEXT NOT NULL REFERENCES books(id) ON DELETE RESTRICT,
    reading_log_id TEXT NULL,
    idempotency_key TEXT NOT NULL,
    effective_date TEXT NOT NULL,
    pages_read INTEGER NOT NULL CHECK (pages_read BETWEEN 1 AND 1000),
    base_xp INTEGER NOT NULL DEFAULT 0 CHECK (base_xp >= 0),
    target_bonus_xp INTEGER NOT NULL DEFAULT 0 CHECK (target_bonus_xp >= 0),
    streak_multiplier_xp INTEGER NOT NULL DEFAULT 0 CHECK (streak_multiplier_xp >= 0),
    book_completion_xp INTEGER NOT NULL DEFAULT 0 CHECK (book_completion_xp >= 0),
    total_earned_xp INTEGER NOT NULL DEFAULT 0 CHECK (total_earned_xp >= 0),
    is_streak_extended BOOLEAN NOT NULL DEFAULT FALSE,
    response_snapshot TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_reading_events_idempotency UNIQUE (user_id, idempotency_key)
);

CREATE TABLE user_completed_books (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id TEXT NOT NULL REFERENCES books(id) ON DELETE RESTRICT,
    book_pages INTEGER NOT NULL CHECK (book_pages > 0),
    awarded_xp INTEGER NOT NULL CHECK (awarded_xp >= 0),
    completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_book_completion UNIQUE (user_id, book_id)
);

CREATE TABLE user_completed_quizzes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    quiz_id TEXT NOT NULL,
    correct_answers INTEGER NOT NULL CHECK (correct_answers >= 0),
    total_questions INTEGER NOT NULL CHECK (total_questions > 0),
    awarded_xp INTEGER NOT NULL CHECK (awarded_xp >= 0),
    completed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_quiz_completion UNIQUE (user_id, quiz_id),
    CONSTRAINT chk_quiz_correct_le_total CHECK (correct_answers <= total_questions)
);
"""

DATA_TABLES = ("users", "books", "user_gamification", "user_daily_progress", "streak_events",
               "gamification_reading_events", "user_completed_books", "user_completed_quizzes")
USER_FIELDS = [f.name for f in dataclass_fields(UserGamificationRecord)]


def connect_sqlite(path: str) -> sqlite3.Connection:
    """Elle yönetilen işlemler (BEGIN IMMEDIATE) ve yabancı anahtar denetimiyle bağlantı."""
    connection = sqlite3.connect(path, isolation_level=None, timeout=30)
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def create_schema(path: str) -> None:
    connection = connect_sqlite(path)
    connection.executescript(SQLITE_DDL)
    connection.close()


class SqlEnv(Env):
    """Geçici bir SQLite dosyası üzerinde gerçek SQL ile çalışan test ortamı."""

    def __init__(self) -> None:
        super().__init__()
        self._dir = tempfile.mkdtemp(prefix="gamification-sql-")
        self.path = os.path.join(self._dir, "test.db")
        create_schema(self.path)
        self.repo = SqlGamificationRepository(lambda: connect_sqlite(self.path), dialect="sqlite")
        self.service = GamificationService(self.repo, clock=self.clock)

    def close(self) -> None:
        shutil.rmtree(self._dir, ignore_errors=True)

    # ─── doğrudan SQL yardımcıları ────────────────────────────────
    def query(self, sql: str, params: Tuple[Any, ...] = ()) -> List[Tuple[Any, ...]]:
        connection = connect_sqlite(self.path)
        try:
            return connection.execute(sql, params).fetchall()
        finally:
            connection.close()

    def execute(self, sql: str, params: Tuple[Any, ...] = ()) -> None:
        connection = connect_sqlite(self.path)
        try:
            connection.execute(sql, params)
        finally:
            connection.close()

    # ─── Env arayüzü ──────────────────────────────────────────────
    def seed_user(self, user_id: str = USER_1, **fields: Any) -> None:
        record = UserGamificationRecord(user_id=user_id, **fields)
        self.execute("INSERT OR IGNORE INTO users (id) VALUES (?)", (user_id,))
        settled = record.streak_settled_through
        self.execute(
            "INSERT INTO user_gamification (user_id, timezone, daily_target_pages, total_xp, current_level, "
            "xp_to_next_level, level_progress_pct, current_streak, longest_streak, freeze_credits, "
            "streak_settled_through) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, record.timezone, record.daily_target_pages, record.total_xp, record.current_level,
             record.xp_to_next_level, record.level_progress_pct, record.current_streak, record.longest_streak,
             record.freeze_credits, None if settled is None else settled.isoformat()))

    def seed_book(self, book_id: str = BOOK_1, pages: int = 1000) -> None:
        self.execute("INSERT INTO books (id, page_count) VALUES (?, ?) ON CONFLICT(id) DO UPDATE SET page_count = excluded.page_count", (book_id, pages))

    def update_user(self, user_id: str, **fields: Any) -> None:
        for name, value in fields.items():
            assert name in USER_FIELDS, name
            value = value.isoformat() if isinstance(value, date) else value
            self.execute(f"UPDATE user_gamification SET {name} = ? WHERE user_id = ?", (value, user_id))

    def user_state(self, user_id: str = USER_1) -> UserGamificationRecord:
        with self.repo.transaction() as tx:
            return tx.lock_user_state(user_id)

    def event_count(self, user_id: str = USER_1) -> int:
        return self.query("SELECT COUNT(*) FROM gamification_reading_events WHERE user_id = ?", (user_id,))[0][0]

    def streak_events(self, user_id: str = USER_1) -> List[Tuple[str, str]]:
        return self.query("SELECT event_date, event_type FROM streak_events WHERE user_id = ? ORDER BY event_date",
                          (user_id,))

    def completed_books(self, user_id: str = USER_1) -> List[str]:
        return [row[0] for row in self.query(
            "SELECT book_id FROM user_completed_books WHERE user_id = ? ORDER BY book_id", (user_id,))]

    def snapshot(self) -> Any:
        """Tüm tabloların sıralı satırları (created_at/updated_at gibi zaman damgaları hariç)."""
        dump = {}
        for table in DATA_TABLES:
            columns = [row[1] for row in self.query(f"PRAGMA table_info({table})")
                       if row[1] not in ("created_at", "updated_at", "completed_at")]
            rows = self.query(f"SELECT {', '.join(columns)} FROM {table}")
            dump[table] = sorted(json.dumps(row, default=str) for row in rows)
        return dump

    def failing_service(self, fail_on: str) -> GamificationService:
        return GamificationService(FailingRepository(self.repo, fail_on), clock=self.clock)
