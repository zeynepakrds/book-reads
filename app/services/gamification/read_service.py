"""
BookReads Gamification — Okuma Servisi (profil ve sıralama)

Saklanan değerler bugüne göre yorumlanır, hiçbir şey yazılmaz:

* **Seri:** `user_gamification.current_streak` en son okuma gününe kadar işlenmiştir. Arada
  okunmayan günler varsa, profil gösterilirken bu günler `settle_until` ile "nitelikli değil"
  sayılarak işlenir (freeze hakkı varsa harcanmış, yoksa seri sıfırlanmış görünür). Veritabanındaki
  değer bir sonraki okuma kaydında aynı kuralla kalıcı olarak güncellenir.
* **Haftalık XP:** kullanıcının saat dilimindeki haftanın pazartesisinden bu yana okuma olaylarından
  ve quiz turlarından kazanılan XP. Sıralamada herkes için varsayılan saat dilimi
  (`DEFAULT_TIMEZONE`) kullanılır; böylece hafta herkes için aynı anda başlar.
* **Rozetler:** kalıcı tablo yoktur; `badge_evaluator` birikimli metriklerden hesaplar.
* **Sıralama (takım kararı K4):** deterministiktir.
    - `weekly`: haftalık XP ↓, güncel seri ↓, toplam XP ↓, user_id ↑
    - `all`:    toplam XP ↓, güncel seri ↓, user_id ↑
  "Güncel seri" profildekiyle aynı değerdir: kullanıcının kendi saat dilimindeki bugüne göre
  `settled_streak` ile işlenir (freeze kuralları dahil). Saklanan `current_streak` okuma
  bırakılınca hemen sıfırlanmadığından sıralamada doğrudan kullanılmaz; bu kural SQL'de
  kurulamayacak kadar karmaşık olduğu için sıralama ve sayfalama burada, Python'da yapılır.
  user_id tekil olduğundan sıra tamdır: aynı veride bir üye iki sayfada birden görünmez.
"""
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from app.core.gamification.badge_evaluator import BadgeMetrics, evaluate_badges
from app.core.gamification.constants import DEFAULT_TIMEZONE, MIN_PAGES_FOR_STREAK
from app.core.gamification.level_engine import calculate_level, level_threshold
from app.core.gamification.streak_engine import (
    StreakState,
    available_freeze_credits,
    compute_effective_date,
    settle_until,
)

from .errors import InvalidRequestError, UserNotFoundError
from .models import LeaderboardRow, UserGamificationRecord
from .ports import GamificationReader
from .service import canonical_uuid

MAX_PAGE_SIZE = 50


@dataclass(frozen=True)
class _Today:
    day: date
    week_start: date
    week_start_utc: datetime


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _week_of(day: date, tz_name: str) -> tuple[date, datetime]:
    monday = day - timedelta(days=day.weekday())
    local = datetime.combine(monday, time.min, tzinfo=ZoneInfo(tz_name))
    return monday, local.astimezone(timezone.utc)


def settled_streak(state: UserGamificationRecord, today: date) -> tuple[StreakState, int]:
    """Bugünden önceki işlenmemiş günleri işleyip (yazmadan) seriyi ve kullanılabilir freeze'i döner."""
    current = StreakState(state.current_streak, state.longest_streak, state.freeze_credits,
                          state.streak_settled_through)
    if current.settled_through is not None and today < current.settled_through:
        return current, current.freeze_credits
    settled, _ = settle_until(current, today)
    return settled, available_freeze_credits(settled, today)


_Ranked = tuple[LeaderboardRow, int]  # (satır, güncel seri)


def _user_order(row: LeaderboardRow) -> int:
    """Son eşitlik bozucu: user_id ↑ (UUID bayt sırası; PostgreSQL'in uuid sıralamasıyla aynı)."""
    return uuid.UUID(row.user_id).int


#: K4 sıralama anahtarları (küçük olan önde).
_RANK_KEYS: dict[str, Callable[[_Ranked], tuple[int, ...]]] = {
    "weekly": lambda r: (-r[0].weekly_xp, -r[1], -r[0].total_xp, _user_order(r[0])),
    "all": lambda r: (-r[0].total_xp, -r[1], _user_order(r[0])),
}


class GamificationReadService:
    """`GET /api/v1/gamification/me` ve `GET /api/v1/leaderboard` için iş mantığı."""

    def __init__(self, reader: GamificationReader, clock: Callable[[], datetime] | None = None) -> None:
        self._reader = reader
        self._clock = clock or _utc_now

    def _today(self, tz_name: str, last_effective_date: date | None, now: datetime | None = None) -> _Today:
        day = compute_effective_date(now or self._clock(), tz_name, last_effective_date)
        week_start, week_start_utc = _week_of(day, tz_name)
        return _Today(day, week_start, week_start_utc)

    def profile(self, user_id: str) -> dict[str, Any]:
        """Oturumdaki üyenin XP, seviye, seri, freeze, haftalık XP ve rozet durumu."""
        user_id = canonical_uuid(user_id, "user_id")
        snap = self._reader.user_snapshot(user_id)
        if snap is None:
            raise UserNotFoundError("Kullanıcı bulunamadı.", "user_id")
        state = snap.state
        today = self._today(state.timezone, snap.last_effective_date)
        streak, freeze_available = settled_streak(state, today.day)
        level = calculate_level(state.total_xp)
        pages_today = self._reader.pages_on(user_id, today.day)
        evaluation = evaluate_badges(BadgeMetrics(
            books_completed=snap.books_completed,
            current_streak=streak.current_streak,
            longest_streak=streak.longest_streak,
            total_pages_read=snap.total_pages_read,
            current_level=level.level,
        ))
        return {
            "user_id": user_id,
            "total_xp": state.total_xp,
            "weekly_xp": self._reader.weekly_xp(user_id, today.week_start, today.week_start_utc),
            "level": {
                "current": level.level,
                "current_level_xp": level_threshold(level.level),
                "next_level_xp": level.next_level_threshold,
                "xp_to_next_level": level.xp_to_next_level,
                "progress_pct": level.progress_pct,
            },
            "streak": {
                "current": streak.current_streak,
                "longest": streak.longest_streak,
                "today_counted": streak.settled_through == today.day,
                "freeze_credits": freeze_available,
                "min_pages": MIN_PAGES_FOR_STREAK,
            },
            "today": {
                "effective_date": today.day.isoformat(),
                "pages_read": pages_today,
                "daily_target_pages": state.daily_target_pages,
            },
            "week_start": today.week_start.isoformat(),
            "timezone": state.timezone,
            "stats": {
                "books_completed": snap.books_completed,
                "total_pages_read": snap.total_pages_read,
                "quizzes_completed": snap.quizzes_completed,
            },
            "badges": [
                {
                    "code": p.badge.code,
                    "title": p.badge.title,
                    "description": p.badge.description,
                    "category": p.badge.category.value,
                    "earned": p.earned,
                    "current_value": p.current_value,
                    "target_value": p.target_value,
                    "progress_pct": p.progress_pct,
                }
                for p in evaluation.progress
            ],
        }

    def _current_streak(self, row: LeaderboardRow, now: datetime) -> int:
        """Profildeki "güncel seri"nin aynısı: kullanıcının kendi bugününe göre işlenmiş seri."""
        day = self._today(row.state.timezone, row.last_effective_date, now).day
        return settled_streak(row.state, day)[0].current_streak

    def leaderboard(
        self, period: str, page: int, size: int, viewer_id: str | None = None,
        friends_only: bool = False,
    ) -> dict[str, Any]:
        """Sayfalı sıralama. `viewer_id` verilirse görenle arasında engel olan üyeler listelenmez.

        ``friends_only`` ile yalnızca görenin kendisi ve arkadaşları sıralanır; `viewer_id` zorunludur.
        """
        if period not in ("weekly", "all"):
            raise InvalidRequestError("period 'weekly' ya da 'all' olmalıdır.", "period")
        if page < 1 or not 1 <= size <= MAX_PAGE_SIZE:
            raise InvalidRequestError(f"page >= 1 ve 1 <= size <= {MAX_PAGE_SIZE} olmalıdır.", "page")
        viewer = canonical_uuid(viewer_id, "viewer_id") if viewer_id else None
        if friends_only and viewer is None:
            raise InvalidRequestError("Arkadaş sıralaması için viewer_id gerekir.", "viewer_id")
        now = self._clock()
        today = self._today(DEFAULT_TIMEZONE, None, now)
        rows = self._reader.leaderboard_rows(
            week_start=today.week_start, week_start_utc=today.week_start_utc, viewer_id=viewer,
            friends_only=friends_only,
        )
        ranked = sorted(
            ((row, self._current_streak(row, now)) for row in rows),
            key=_RANK_KEYS[period],
        )
        start = (page - 1) * size
        items = []
        for index, (row, streak) in enumerate(ranked[start:start + size]):
            items.append({
                "rank": (page - 1) * size + index + 1,
                "user_id": row.user_id,
                "username": row.username,
                "display_name": row.display_name,
                "avatar_color": row.avatar_color,
                "avatar_icon": row.avatar_icon,
                "total_xp": row.total_xp,
                "weekly_xp": row.weekly_xp,
                "level": calculate_level(row.total_xp).level,
                "current_streak": streak,
                "is_me": row.user_id == viewer,
            })
        return {
            "period": period,
            "week_start": today.week_start.isoformat(),
            "page": page,
            "size": size,
            "total": len(ranked),
            "items": items,
        }
