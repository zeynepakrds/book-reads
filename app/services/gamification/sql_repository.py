"""
BookReads Gamification — SQL Repository (PostgreSQL üretimde, SQLite testlerde)

Yalnızca Python DB-API 2.0 arayüzünü kullanır; belirli bir ORM'e bağlı değildir:

    PostgreSQL (psycopg 3 / psycopg2):
        repo = SqlGamificationRepository(lambda: psycopg.connect(DSN), dialect="postgresql")
    SQLite (testler):
        repo = SqlGamificationRepository(lambda: sqlite3.connect(path, isolation_level=None),
                                         dialect="sqlite")

Her `transaction()` kendi bağlantısını alır (havuz kullanılıyorsa `connect` havuzdan bağlantı
döndürmeli, `close()` bağlantıyı havuza iade etmelidir). Başarıda commit, hatada rollback yapılır.
Kullanıcı satırı PostgreSQL'de `SELECT ... FOR UPDATE` ile kilitlenir; SQLite'ta `BEGIN IMMEDIATE`
yazma kilidi alır. SQL metinleri `?` yer tutucusuyla yazılır, PostgreSQL için `%s`'e çevrilir.

Backend'in tablo adları farklıysa `SqlNames` ile verilir (kullanıcı ve kitap tabloları).
"""
import json
import re
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from .errors import InvalidRequestError, UserNotFoundError
from .models import (
    BookRecord,
    DailyProgressRecord,
    ReadingEvent,
    UserGamificationRecord,
)

DIALECTS = ("postgresql", "sqlite")
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

_USER_COLUMNS = (
    "user_id, timezone, daily_target_pages, total_xp, current_level, xp_to_next_level, "
    "level_progress_pct, current_streak, longest_streak, freeze_credits, streak_settled_through"
)
_EVENT_COLUMNS = (
    "id, user_id, book_id, idempotency_key, effective_date, pages_read, base_xp, target_bonus_xp, "
    "streak_multiplier_xp, book_completion_xp, total_earned_xp, is_streak_extended, "
    "response_snapshot, reading_log_id"
)


@dataclass(frozen=True)
class SqlNames:
    """Backend ekibinin tablo/sütun adları (varsayılanlar `users` ve `books` tablolarıdır)."""

    users_table: str = "users"
    users_id: str = "id"
    books_table: str = "books"
    books_id: str = "id"
    books_pages: str = "page_count"

    def __post_init__(self) -> None:
        for value in (self.users_table, self.users_id, self.books_table, self.books_id, self.books_pages):
            if not _IDENTIFIER.match(value):
                raise ValueError(f"Geçersiz SQL tanımlayıcısı: {value!r}")


def _text(value: Any) -> str | None:
    """UUID ve metin değerlerini küçük harfli metne çevirir (PostgreSQL UUID nesnesi döndürür)."""
    return None if value is None else str(value).lower()


def _date(value: Any) -> date | None:
    """PostgreSQL `date` nesnesini veya SQLite metnini `date`'e çevirir."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _iso(value: date) -> str:
    return value.isoformat()


class SqlGamificationRepository:
    """`GamificationRepository` arayüzünün DB-API 2.0 tabanlı uygulaması."""

    def __init__(
        self,
        connect: Callable[[], Any],
        dialect: str = "postgresql",
        names: SqlNames | None = None,
    ) -> None:
        if dialect not in DIALECTS:
            raise ValueError(f"dialect şunlardan biri olmalıdır: {', '.join(DIALECTS)}")
        self._connect = connect
        self._dialect = dialect
        self._names = names or SqlNames()

    @contextmanager
    def transaction(self) -> Iterator["_SqlTransaction"]:
        """Yeni bir atomik işlem: başarıda commit, hatada rollback, sonunda bağlantıyı kapatır."""
        connection = self._connect()
        try:
            if self._dialect == "sqlite":
                connection.execute("BEGIN IMMEDIATE")
            yield _SqlTransaction(connection, self._dialect, self._names)
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()


class _SqlTransaction:
    def __init__(self, connection: Any, dialect: str, names: SqlNames) -> None:
        self._conn = connection
        self._pg = dialect == "postgresql"
        self._n = names

    def _run(self, sql: str, params: Sequence[Any] = ()) -> Any:
        if self._pg:
            sql = sql.replace("?", "%s")
        cursor = self._conn.cursor()
        cursor.execute(sql, tuple(params))
        return cursor

    # ─── kullanıcı ────────────────────────────────────────────────
    def lock_user_state(self, user_id: str) -> UserGamificationRecord:
        n = self._n
        if self._run(f"SELECT 1 FROM {n.users_table} WHERE {n.users_id} = ?", (user_id,)).fetchone() is None:
            raise UserNotFoundError("Kullanıcı bulunamadı.", "user_id")
        self._run("INSERT INTO user_gamification (user_id) VALUES (?) ON CONFLICT (user_id) DO NOTHING", (user_id,))
        lock = " FOR UPDATE" if self._pg else ""
        row = self._run(f"SELECT {_USER_COLUMNS} FROM user_gamification WHERE user_id = ?{lock}", (user_id,)).fetchone()
        return UserGamificationRecord(
            user_id=_text(row[0]), timezone=row[1], daily_target_pages=int(row[2]), total_xp=int(row[3]),
            current_level=int(row[4]), xp_to_next_level=int(row[5]), level_progress_pct=float(row[6]),
            current_streak=int(row[7]), longest_streak=int(row[8]), freeze_credits=int(row[9]),
            streak_settled_through=_date(row[10]),
        )

    def save_user_state(self, record: UserGamificationRecord) -> None:
        self._run(
            "UPDATE user_gamification SET total_xp = ?, current_level = ?, xp_to_next_level = ?, "
            "level_progress_pct = ?, current_streak = ?, longest_streak = ?, freeze_credits = ?, "
            "streak_settled_through = ?, updated_at = CURRENT_TIMESTAMP WHERE user_id = ?",
            (record.total_xp, record.current_level, record.xp_to_next_level, record.level_progress_pct,
             record.current_streak, record.longest_streak, record.freeze_credits,
             None if record.streak_settled_through is None else _iso(record.streak_settled_through),
             record.user_id),
        )

    # ─── idempotency ve olaylar ───────────────────────────────────
    def find_event(self, user_id: str, idempotency_key: str) -> ReadingEvent | None:
        row = self._run(
            f"SELECT {_EVENT_COLUMNS} FROM gamification_reading_events WHERE user_id = ? AND idempotency_key = ?",
            (user_id, idempotency_key),
        ).fetchone()
        if row is None:
            return None
        snapshot = row[12]
        return ReadingEvent(
            id=_text(row[0]), user_id=_text(row[1]), book_id=_text(row[2]), idempotency_key=_text(row[3]),
            effective_date=_date(row[4]), pages_read=int(row[5]), base_xp=int(row[6]),
            target_bonus_xp=int(row[7]), streak_multiplier_xp=int(row[8]), book_completion_xp=int(row[9]),
            total_earned_xp=int(row[10]), is_streak_extended=bool(row[11]),
            response=json.loads(snapshot) if isinstance(snapshot, str) else dict(snapshot),
            reading_log_id=_text(row[13]),
        )

    def insert_event(self, event: ReadingEvent) -> None:
        json_param = "CAST(? AS JSONB)" if self._pg else "?"
        self._run(
            "INSERT INTO gamification_reading_events (id, user_id, book_id, reading_log_id, idempotency_key, "
            "effective_date, pages_read, base_xp, target_bonus_xp, streak_multiplier_xp, book_completion_xp, "
            f"total_earned_xp, is_streak_extended, response_snapshot) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, {json_param})",
            (event.id, event.user_id, event.book_id, event.reading_log_id, event.idempotency_key,
             _iso(event.effective_date), event.pages_read, event.base_xp, event.target_bonus_xp,
             event.streak_multiplier_xp, event.book_completion_xp, event.total_earned_xp,
             event.is_streak_extended, json.dumps(event.response, ensure_ascii=False)),
        )

    # ─── kitap ────────────────────────────────────────────────────
    def get_book(self, book_id: str) -> BookRecord | None:
        n = self._n
        row = self._run(f"SELECT {n.books_pages} FROM {n.books_table} WHERE {n.books_id} = ?", (book_id,)).fetchone()
        if row is None:
            return None
        if row[0] is None or int(row[0]) <= 0:
            raise InvalidRequestError("Kitabın sayfa sayısı katalogda tanımlı değil.", "book_id")
        return BookRecord(book_id, int(row[0]))

    def is_book_completed(self, user_id: str, book_id: str) -> bool:
        row = self._run(
            "SELECT 1 FROM user_completed_books WHERE user_id = ? AND book_id = ?", (user_id, book_id)).fetchone()
        return row is not None

    def sum_book_pages(self, user_id: str, book_id: str) -> int:
        row = self._run(
            "SELECT COALESCE(SUM(pages_read), 0) FROM gamification_reading_events WHERE user_id = ? AND book_id = ?",
            (user_id, book_id)).fetchone()
        return int(row[0])

    def insert_book_completion(self, user_id: str, book_id: str, book_pages: int, awarded_xp: int) -> bool:
        cursor = self._run(
            "INSERT INTO user_completed_books (user_id, book_id, book_pages, awarded_xp) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (user_id, book_id) DO NOTHING", (user_id, book_id, book_pages, awarded_xp))
        return cursor.rowcount == 1

    # ─── günlük ilerleme ve streak olayları ───────────────────────
    def get_last_effective_date(self, user_id: str) -> date | None:
        row = self._run("SELECT MAX(effective_date) FROM user_daily_progress WHERE user_id = ?", (user_id,)).fetchone()
        return _date(row[0])

    def get_daily_progress(self, user_id: str, effective_date: date) -> DailyProgressRecord | None:
        row = self._run(
            "SELECT user_id, effective_date, daily_target_snapshot, streak_before, pages_total, qualified "
            "FROM user_daily_progress WHERE user_id = ? AND effective_date = ?",
            (user_id, _iso(effective_date))).fetchone()
        if row is None:
            return None
        return DailyProgressRecord(
            user_id=_text(row[0]), effective_date=_date(row[1]), daily_target_snapshot=int(row[2]),
            streak_before=int(row[3]), pages_total=int(row[4]), qualified=bool(row[5]))

    def save_daily_progress(self, record: DailyProgressRecord) -> None:
        self._run(
            "INSERT INTO user_daily_progress (user_id, effective_date, daily_target_snapshot, streak_before, "
            "pages_total, qualified) VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT (user_id, effective_date) DO UPDATE "
            "SET pages_total = excluded.pages_total, qualified = excluded.qualified",
            (record.user_id, _iso(record.effective_date), record.daily_target_snapshot, record.streak_before,
             record.pages_total, record.qualified))

    def add_streak_events(self, user_id: str, freeze_days: Sequence[date], reset_days: Sequence[date]) -> None:
        for kind, days in (("freeze", freeze_days), ("break", reset_days)):
            for day in days:
                self._run(
                    "INSERT INTO streak_events (user_id, event_date, event_type) VALUES (?, ?, ?) "
                    "ON CONFLICT (user_id, event_date) DO NOTHING", (user_id, _iso(day), kind))

    # ─── quiz ─────────────────────────────────────────────────────
    def insert_quiz_completion(
        self, user_id: str, quiz_id: str, correct_answers: int, total_questions: int, awarded_xp: int,
    ) -> bool:
        cursor = self._run(
            "INSERT INTO user_completed_quizzes (user_id, quiz_id, correct_answers, total_questions, awarded_xp) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT (user_id, quiz_id) DO NOTHING",
            (user_id, quiz_id, correct_answers, total_questions, awarded_xp))
        return cursor.rowcount == 1
