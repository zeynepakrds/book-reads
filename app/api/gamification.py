"""Oyunlaştırma ucunun (``POST /api/v1/reading-logs``) uygulamaya bağlanması.

Oyunlaştırma ekibinin servisi (``app/services/gamification``) ve router'ı (``app/api/v1``)
olduğu gibi kullanılır; burada yalnızca backend tarafındaki üç bağımlılık verilir
(``docs/12_backend_integration_guide.md`` Bölüm 2):

* **Depo:** ``SqlGamificationRepository``, uygulamanın kendi SQLAlchemy motorunun havuzlu
  DB-API bağlantılarıyla (``engine.raw_connection``) çalışır.
* **Kimlik:** kullanıcı kimliği yalnızca üye oturumundan gelir (``current_member``);
  yönetici oturumu ve servis anahtarı bu uca erişemez.
* **Hız sınırı:** üye başına dakikalık sınır (``READING_LOGS_PER_MINUTE``, varsayılan 30);
  aşılırsa ``429 too_many_attempts`` ve ``Retry-After``.

SQLite notu: SQLAlchemy ``Uuid`` sütunlarını SQLite'ta tiresiz 32 karakter olarak saklar;
oyunlaştırma deposu ise kimlikleri tireli metinle sorgular. ``_SqliteUuidConnection`` bu
farkı yalnızca SQLite'ta, bağlantı katmanında çevirir. PostgreSQL'de bağlantı olduğu gibi
kullanılır (yerel UUID türü iki biçimi de kabul eder).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Callable, Sequence
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import Engine

from app.api.deps import current_member, optional_member
from app.api.reading_shelf_sync import ShelfSyncRepository
from app.api.v1.router import create_router
from app.core.rate_limit import SlidingWindowLimiter
from app.db.users import User, UserSession
from app.services.books import CatalogError
from app.services.gamification import GamificationService, UserNotFoundError
from app.services.gamification.read_service import (
    MAX_PAGE_SIZE,
    GamificationReadService,
)
from app.services.gamification.sql_reader import SqlGamificationReader

_DASHED = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)
_HEX = re.compile(r"^[0-9a-f]{32}$")


def _to_db(value: Any) -> Any:
    if isinstance(value, str) and _DASHED.match(value):
        return uuid.UUID(value).hex
    return value


def _from_db(value: Any) -> Any:
    if isinstance(value, str) and _HEX.match(value):
        return str(uuid.UUID(value))
    return value


class _SqliteUuidCursor:
    def __init__(self, cursor: Any) -> None:
        self._cursor = cursor

    def execute(self, sql: str, params: Sequence[Any] = ()) -> _SqliteUuidCursor:
        self._cursor.execute(sql, tuple(_to_db(p) for p in params))
        return self

    def fetchone(self) -> tuple | None:
        row = self._cursor.fetchone()
        return None if row is None else tuple(_from_db(v) for v in row)

    def fetchall(self) -> list[tuple]:
        return [tuple(_from_db(v) for v in row) for row in self._cursor.fetchall()]

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount


class _SqliteUuidConnection:
    """SQLite DB-API bağlantısı: tireli UUID parametrelerini SQLAlchemy'nin biçimine çevirir."""

    def __init__(self, connection: Any) -> None:
        self._connection = connection

    def execute(self, sql: str) -> Any:  # yalnızca ``BEGIN IMMEDIATE`` için
        return self._connection.execute(sql)

    def cursor(self) -> _SqliteUuidCursor:
        return _SqliteUuidCursor(self._connection.cursor())

    def commit(self) -> None:
        self._connection.commit()

    def rollback(self) -> None:
        self._connection.rollback()

    def close(self) -> None:
        self._connection.close()


def _connector(engine: Engine) -> Callable[[], Any]:
    dialect = engine.dialect.name
    connect: Callable[[], Any]
    if dialect == "postgresql":
        connect = engine.raw_connection
    elif dialect == "sqlite":

        def connect() -> _SqliteUuidConnection:
            return _SqliteUuidConnection(engine.raw_connection())

    else:  # pragma: no cover - desteklenen yalnızca bu ikisi
        raise ValueError(
            f"Oyunlaştırma deposu bu veritabanını desteklemiyor: {dialect}"
        )

    return connect


def build_service(engine: Engine) -> GamificationService:
    """Uygulamanın motoruna bağlı oyunlaştırma servisini kurar."""
    return GamificationService(
        ShelfSyncRepository(_connector(engine), dialect=engine.dialect.name)
    )


def build_read_service(engine: Engine) -> GamificationReadService:
    """Profil ve sıralama uçlarının kullandığı okuma servisini kurar."""
    return GamificationReadService(
        SqlGamificationReader(_connector(engine), dialect=engine.dialect.name)
    )


def gamification_service(request: Request) -> GamificationService:
    return request.app.state.gamification_service


def read_service(request: Request) -> GamificationReadService:
    return request.app.state.gamification_read_service


def reading_log_user_id(
    request: Request,
    member: Annotated[tuple[User, UserSession], Depends(current_member)],
) -> str:
    """Oturumdaki üyenin kimliği; üye başına dakikalık sınırı da uygular."""
    user = member[0]
    limiter: SlidingWindowLimiter = request.app.state.reading_log_limiter
    key = str(user.id)
    if not limiter.hit(key):
        raise CatalogError(
            429,
            "too_many_attempts",
            "Çok fazla okuma kaydı gönderildi. Biraz sonra tekrar dene.",
            headers={"Retry-After": str(max(1, limiter.retry_after(key)))},
        )
    return key


def reading_logs_router() -> APIRouter:
    return create_router(gamification_service, reading_log_user_id)


#: ``GET /api/v1/gamification/me`` ve ``GET /api/v1/leaderboard``.
router = APIRouter(prefix="/api/v1", tags=["gamification"])

MemberDep = Annotated[tuple[User, UserSession], Depends(current_member)]
ReadServiceDep = Annotated[GamificationReadService, Depends(read_service)]


@router.get("/gamification/me", summary="XP, seviye, seri, freeze, haftalık XP ve rozetlerim")
@router.get("/users/me/gamification", summary="XP, seviye, seri, freeze, haftalık XP ve rozetlerim")
def my_gamification(member: MemberDep, service: ReadServiceDep) -> dict[str, Any]:
    try:
        return service.profile(str(member[0].id))
    except UserNotFoundError as exc:  # pragma: no cover - oturum varsa üye de vardır
        raise CatalogError(404, "user_not_found", exc.message) from exc


@router.get("/leaderboard", summary="Sıralama (haftalık ya da tüm zamanlar)")
def leaderboard(
    service: ReadServiceDep,
    viewer: Annotated[tuple[User, UserSession] | None, Depends(optional_member)],
    period: Annotated[Literal["weekly", "all"], Query()] = "weekly",
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    size: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = 20,
    scope: Annotated[Literal["all", "friends"], Query()] = "all",
) -> dict[str, Any]:
    """Herkese açıktır. Üye oturumuyla çağrılırsa, üyeyi engellediği ya da üyenin engellediği
    okurlar listede görünmez (``docs/13_friends_api.md``) ve üyenin satırı ``is_me`` ile işaretlenir.

    ``scope=friends`` üye oturumu ister ve yalnızca görenin kendisiyle arkadaşlarını sıralar."""
    viewer_id = str(viewer[0].id) if viewer else None
    friends_only = scope == "friends"
    if friends_only and viewer_id is None:
        raise CatalogError(401, "unauthorized", "Bu işlem için giriş yapmalısın.")
    return service.leaderboard(period, page, size, viewer_id, friends_only=friends_only)
