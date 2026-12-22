"""
BookReads Gamification — SQL Okuma Sorguları (profil ve sıralama)

`SqlGamificationRepository` ile aynı DB-API bağlantı fabrikasını kullanır; kilit almaz ve
hiçbir şey yazmaz. SQL metinleri `?` yer tutucusuyla yazılır, PostgreSQL için `%s`'e çevrilir.

Tarih/zaman parametreleri:
  * `effective_date` (DATE): iki veritabanında da ISO metni (`2026-11-16`) olarak gönderilir.
  * `completed_at` (TIMESTAMPTZ): PostgreSQL'e saat dilimli `datetime`, SQLite'a ise sütunun
    varsayılanıyla (`CURRENT_TIMESTAMP`, UTC) aynı biçimde metin (`2026-11-16 21:00:00`) gider.
"""
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from datetime import date, datetime, timezone
from typing import Any

from .models import LeaderboardRow, UserGamificationRecord, UserSnapshot
from .sql_repository import _USER_COLUMNS, DIALECTS, _date, _text

PERIODS = ("weekly", "all")

_WEEKLY_XP = (
    "SELECT user_id, SUM(xp) AS xp FROM ("
    " SELECT user_id, total_earned_xp AS xp FROM gamification_reading_events WHERE effective_date >= ?"
    " UNION ALL"
    " SELECT user_id, awarded_xp AS xp FROM user_completed_quizzes WHERE completed_at >= ?"
    ") w0 GROUP BY user_id"
)
_NOT_BLOCKED = (
    " AND NOT EXISTS (SELECT 1 FROM friendships f WHERE f.status = 'blocked' AND ("
    "(f.user_low_id = ? AND f.user_high_id = u.id) OR (f.user_high_id = ? AND f.user_low_id = u.id)))"
)
#: Görenin kendisi ve kabul edilmiş arkadaşları (çift tek satırdır, iki yön de aranır).
_ONLY_FRIENDS = (
    " AND (u.id = ? OR EXISTS (SELECT 1 FROM friendships f WHERE f.status = 'accepted' AND ("
    "(f.user_low_id = ? AND f.user_high_id = u.id) OR (f.user_high_id = ? AND f.user_low_id = u.id))))"
)
#: Profilin "bugün"ü hesaplarken kullandığı son etkin gün (bkz. ``user_snapshot``).
_LAST_DAY = "SELECT user_id, MAX(effective_date) AS last_day FROM user_daily_progress GROUP BY user_id"
_STATE_COLUMNS = (
    "g.timezone, g.daily_target_pages, g.current_level, g.xp_to_next_level, g.level_progress_pct, "
    "g.current_streak, g.longest_streak, g.freeze_credits, g.streak_settled_through"
)


def _state_from_row(user_id: str, total_xp: int, row: Sequence[Any]) -> UserGamificationRecord:
    """`_STATE_COLUMNS` sırasındaki değerlerden kayıt üretir; satır yoksa (LEFT JOIN) varsayılanlar."""
    if row[0] is None:
        return UserGamificationRecord(user_id=user_id, total_xp=total_xp)
    return UserGamificationRecord(
        user_id=user_id, timezone=row[0], daily_target_pages=int(row[1]), total_xp=total_xp,
        current_level=int(row[2]), xp_to_next_level=int(row[3]), level_progress_pct=float(row[4]),
        current_streak=int(row[5]), longest_streak=int(row[6]), freeze_credits=int(row[7]),
        streak_settled_through=_date(row[8]),
    )


class SqlGamificationReader:
    """`GamificationReader` arayüzünün DB-API 2.0 tabanlı uygulaması."""

    def __init__(self, connect: Callable[[], Any], dialect: str = "postgresql") -> None:
        if dialect not in DIALECTS:
            raise ValueError(f"dialect şunlardan biri olmalıdır: {', '.join(DIALECTS)}")
        self._connect = connect
        self._pg = dialect == "postgresql"

    # ─── yardımcılar ──────────────────────────────────────────────
    @contextmanager
    def _cursor(self) -> Iterator[Callable[..., Any]]:
        connection = self._connect()
        try:
            def run(sql: str, params: Sequence[Any] = ()) -> Any:
                if self._pg:
                    sql = sql.replace("?", "%s")
                cursor = connection.cursor()
                cursor.execute(sql, tuple(params))
                return cursor

            yield run
        finally:
            connection.rollback()
            connection.close()

    def _ts(self, value: datetime) -> Any:
        utc = value.astimezone(timezone.utc)
        return utc if self._pg else utc.strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def _scalar(run: Callable[..., Any], sql: str, params: Sequence[Any]) -> int:
        row = run(sql, params).fetchone()
        return int(row[0] or 0) if row else 0

    # ─── profil ───────────────────────────────────────────────────
    def user_snapshot(self, user_id: str) -> UserSnapshot | None:
        with self._cursor() as run:
            if run("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is None:
                return None
            row = run(f"SELECT {_USER_COLUMNS} FROM user_gamification WHERE user_id = ?", (user_id,)).fetchone()
            state = UserGamificationRecord(user_id=user_id) if row is None else UserGamificationRecord(
                user_id=_text(row[0]), timezone=row[1], daily_target_pages=int(row[2]), total_xp=int(row[3]),
                current_level=int(row[4]), xp_to_next_level=int(row[5]), level_progress_pct=float(row[6]),
                current_streak=int(row[7]), longest_streak=int(row[8]), freeze_credits=int(row[9]),
                streak_settled_through=_date(row[10]),
            )
            last = run("SELECT MAX(effective_date) FROM user_daily_progress WHERE user_id = ?", (user_id,)).fetchone()
            return UserSnapshot(
                state=state,
                last_effective_date=_date(last[0]) if last else None,
                books_completed=self._scalar(
                    run, "SELECT COUNT(*) FROM user_completed_books WHERE user_id = ?", (user_id,)),
                total_pages_read=self._scalar(
                    run, "SELECT COALESCE(SUM(pages_read), 0) FROM gamification_reading_events WHERE user_id = ?",
                    (user_id,)),
                quizzes_completed=self._scalar(
                    run, "SELECT COUNT(*) FROM user_completed_quizzes WHERE user_id = ?", (user_id,)),
            )

    def pages_on(self, user_id: str, day: date) -> int:
        with self._cursor() as run:
            return self._scalar(
                run, "SELECT pages_total FROM user_daily_progress WHERE user_id = ? AND effective_date = ?",
                (user_id, day.isoformat()))

    def weekly_xp(self, user_id: str, week_start: date, week_start_utc: datetime) -> int:
        with self._cursor() as run:
            row = run(
                f"SELECT xp FROM ({_WEEKLY_XP}) w WHERE w.user_id = ?",
                (week_start.isoformat(), self._ts(week_start_utc), user_id),
            ).fetchone()
            return int(row[0] or 0) if row else 0

    # ─── sıralama ─────────────────────────────────────────────────
    def leaderboard_rows(
        self, *, week_start: date, week_start_utc: datetime, viewer_id: str | None,
        friends_only: bool = False,
    ) -> list[LeaderboardRow]:
        """Sıralamaya girebilecek tüm aktif üyeler (görenle arasında engel olanlar hariç), sırasız.

        ``friends_only`` ile liste görenin kendisi ve kabul edilmiş arkadaşlarıyla sınırlanır.

        Sıralama ve sayfalama burada değil okuma servisinde yapılır: K4'ün ikinci anahtarı
        "güncel seri"dir ve bu, profildeki gibi freeze kurallarıyla bugüne göre hesaplanır
        (``read_service.settled_streak``); saklanan ``current_streak`` eskimiş olabilir.
        """
        where = " WHERE u.is_active = ?"
        where_params: list[Any] = [True]
        if viewer_id is not None:
            where += _NOT_BLOCKED
            where_params += [viewer_id, viewer_id]
        if friends_only:
            if viewer_id is None:
                raise ValueError("friends_only için viewer_id gerekir.")
            where += _ONLY_FRIENDS
            where_params += [viewer_id, viewer_id, viewer_id]
        weekly_params = [week_start.isoformat(), self._ts(week_start_utc)]
        sql = (
            "SELECT u.id, u.username, u.display_name, u.avatar_color, u.avatar_icon, "
            "COALESCE(g.total_xp, 0) AS total_xp, COALESCE(w.xp, 0) AS weekly_xp, d.last_day, "
            f"{_STATE_COLUMNS} FROM users u "
            "LEFT JOIN user_gamification g ON g.user_id = u.id "
            f"LEFT JOIN ({_WEEKLY_XP}) w ON w.user_id = u.id "
            f"LEFT JOIN ({_LAST_DAY}) d ON d.user_id = u.id"
            f"{where}"
        )
        with self._cursor() as run:
            rows = run(sql, [*weekly_params, *where_params]).fetchall()
        result = []
        for row in rows:
            user_id, total_xp = _text(row[0]), int(row[5])
            result.append(LeaderboardRow(
                user_id=user_id, username=row[1], display_name=row[2], avatar_color=row[3],
                avatar_icon=row[4], total_xp=total_xp, weekly_xp=int(row[6]),
                state=_state_from_row(user_id, total_xp, row[8:]),
                last_effective_date=_date(row[7]),
            ))
        return result
