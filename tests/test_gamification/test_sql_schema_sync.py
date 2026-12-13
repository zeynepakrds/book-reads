"""
Hafta 5 — Şema senkronu: PostgreSQL migration dosyası ile SQLite test şeması ve sabitler tutarlı mı?

Testler SQLite'ta çalıştığı için, PostgreSQL şemasından sapma sessizce testleri anlamsızlaştırabilir.
Bu dosya iki şemanın tablolarını ve sütunlarını, ayrıca temel kısıtları sabitlerle karşılaştırır.
"""
import re
import sqlite3

import pytest
from pathlib import Path

from app.core.gamification.constants import (
    DEFAULT_DAILY_TARGET_PAGES,
    DEFAULT_TIMEZONE,
    FREEZE_CREDITS_PER_WEEK,
    MAX_PAGES_PER_REQUEST,
)
from support_sql import SQLITE_DDL

MIGRATION = Path(__file__).resolve().parents[2] / "db" / "migrations" / "005_gamification.sql"
SKIPPED_LINE_STARTS = ("--", "CONSTRAINT", "PRIMARY KEY", "UNIQUE", "CHECK", "FOREIGN KEY")
GAMIFICATION_TABLES = {"user_gamification", "user_daily_progress", "streak_events",
                       "gamification_reading_events", "user_completed_books", "user_completed_quizzes"}


def migration_text():
    return MIGRATION.read_text(encoding="utf-8")


def migration_tables():
    """{tablo: {sütun: not_null_mu}} — migration dosyasındaki CREATE TABLE bloklarından."""
    tables = {}
    for name, body in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", migration_text(), re.S):
        columns = {}
        for line in body.splitlines():
            line = line.strip().rstrip(",")
            if not line or line.upper().startswith(SKIPPED_LINE_STARTS):
                continue
            columns[line.split()[0]] = "NOT NULL" in line.upper()
        tables[name] = columns
    return tables


def sqlite_tables():
    connection = sqlite3.connect(":memory:")
    connection.executescript(SQLITE_DDL)
    tables = {}
    for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
        tables[name] = {row[1]: bool(row[3]) for row in connection.execute(f"PRAGMA table_info({name})")}
    connection.close()
    return tables


class TestMigrationMatchesTestSchema:
    def test_migration_defines_all_gamification_tables(self):
        assert set(migration_tables()) == GAMIFICATION_TABLES

    def test_every_table_has_the_same_columns_in_both_schemas(self):
        pg, lite = migration_tables(), sqlite_tables()
        for table in GAMIFICATION_TABLES:
            assert set(pg[table]) == set(lite[table]), table

    def test_not_null_flags_match(self):
        pg, lite = migration_tables(), sqlite_tables()
        for table in GAMIFICATION_TABLES:
            for column, not_null in pg[table].items():
                if "PRIMARY KEY" in migration_text().split(f"CREATE TABLE IF NOT EXISTS {table} (")[1].split("\n);")[0] \
                        and column in ("user_id", "id", "effective_date", "event_date"):
                    continue          # birincil anahtar sütunlarında SQLite not_null bayrağı farklı raporlayabilir
                assert lite[table][column] == not_null, f"{table}.{column}"

    def test_migration_is_one_transaction_and_rerunnable(self):
        text = migration_text()
        assert text.count("BEGIN;") == 1 and text.count("COMMIT;") == 1
        assert text.count("CREATE TABLE") == text.count("CREATE TABLE IF NOT EXISTS")
        assert text.count("CREATE INDEX") == text.count("CREATE INDEX IF NOT EXISTS")

    def test_required_unique_constraints_exist(self):
        text = migration_text()
        assert "UNIQUE (user_id, idempotency_key)" in text
        assert "UNIQUE (user_id, book_id)" in text
        assert "UNIQUE (user_id, quiz_id)" in text
        assert "response_snapshot JSONB NOT NULL" in text


class TestSchemaMatchesCoreConstants:
    def test_defaults_and_limits_come_from_the_constants(self):
        text = migration_text()
        assert f"DEFAULT '{DEFAULT_TIMEZONE}'" in text
        assert f"daily_target_pages INTEGER NOT NULL DEFAULT {DEFAULT_DAILY_TARGET_PAGES}" in text
        assert f"pages_read BETWEEN 1 AND {MAX_PAGES_PER_REQUEST}" in text
        assert f"freeze_credits BETWEEN 0 AND {FREEZE_CREDITS_PER_WEEK}" in text
        assert "DEFAULT 100 CHECK (xp_to_next_level" in text      # Level 1 → 2 için 100 XP

    def test_sqlite_test_schema_uses_the_same_defaults_and_limits(self):
        for fragment in (f"DEFAULT '{DEFAULT_TIMEZONE}'", f"DEFAULT {DEFAULT_DAILY_TARGET_PAGES}",
                         f"pages_read BETWEEN 1 AND {MAX_PAGES_PER_REQUEST}",
                         f"freeze_credits BETWEEN 0 AND {FREEZE_CREDITS_PER_WEEK}"):
            assert fragment in SQLITE_DDL


@pytest.mark.parametrize("table", ["gamification_reading_events", "user_completed_books"])
def test_book_foreign_key_matches_both_schemas(table):
    body = migration_text().split(f"CREATE TABLE IF NOT EXISTS {table} (")[1].split("\n);")[0]
    assert re.search(r"\bbook_id\s+UUID\s+NOT NULL\s+REFERENCES\s+books\s*\(id\)\s+ON DELETE RESTRICT\b", body, re.I)
    connection = sqlite3.connect(":memory:")
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SQLITE_DDL)
        assert any(row[2:5] == ("books", "book_id", "id") and row[6] == "RESTRICT"
                   for row in connection.execute(f"PRAGMA foreign_key_list({table})"))
        connection.execute("INSERT INTO users (id) VALUES ('u')")
        insert = (
            "INSERT INTO gamification_reading_events "
            "(id, user_id, book_id, idempotency_key, effective_date, pages_read, response_snapshot) "
            "VALUES ('e', 'u', 'b', 'k', '2026-11-20', 10, '{}')"
            if table == "gamification_reading_events" else
            "INSERT INTO user_completed_books (user_id, book_id, book_pages, awarded_xp) "
            "VALUES ('u', 'b', 100, 20)"
        )
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.execute(insert)
        connection.execute("INSERT INTO books (id, page_count) VALUES ('b', 100)")
        connection.execute(insert)
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            connection.execute("DELETE FROM books WHERE id = 'b'")
    finally:
        connection.close()
