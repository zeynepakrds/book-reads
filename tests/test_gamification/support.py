"""
Hafta 5 test altyapısı (test dosyası değildir; testler tarafından içe aktarılır).

* `FixedClock`        elle ilerletilebilen sunucu saati
* `FailingRepository` belirli bir repository işleminde hata fırlatan sarmalayıcı (atomiklik testleri)
* `Env`               servis + depo + yardımcılar; `MemoryEnv` bellek içi, `SqlEnv` (support_sql.py) SQL
"""
import uuid
from contextlib import contextmanager
from dataclasses import replace
from datetime import date, datetime, timedelta
from typing import Any, Dict, Iterator, List, Optional, Tuple

from app.services.gamification import (
    GamificationService,
    MemoryGamificationRepository,
    ReadingLogCommand,
    ReadingOutcome,
    UserGamificationRecord,
)

USER_1 = "11111111-1111-4111-8111-111111111111"
USER_2 = "22222222-2222-4222-8222-222222222222"
BOOK_1 = "b4a8e321-72fc-4cb3-911b-9a8c1f9b3e10"
BOOK_2 = "c5b9f432-83fd-4dc4-a22c-ab9d2fac4f21"
DEFAULT_NOW = "2026-11-20T18:45:00+00:00"    # İstanbul'da 21:45, Cuma


def key(number: int) -> str:
    """Sıra numarasından deterministik bir Idempotency-Key (UUID)."""
    return f"00000000-0000-4000-8000-{number:012d}"


class FixedClock:
    """Elle ayarlanabilen UTC saati."""

    def __init__(self, iso: str = DEFAULT_NOW) -> None:
        self._now = datetime.fromisoformat(iso)

    def __call__(self) -> datetime:
        return self._now

    def set(self, iso: str) -> None:
        self._now = datetime.fromisoformat(iso)

    def advance(self, **kwargs: float) -> None:
        self._now += timedelta(**kwargs)


class _FailingTransaction:
    def __init__(self, inner: Any, fail_on: str) -> None:
        self._inner = inner
        self._fail_on = fail_on

    def __getattr__(self, name: str) -> Any:
        target = getattr(self._inner, name)
        if name != self._fail_on:
            return target

        def explode(*_args: Any, **_kwargs: Any) -> None:
            raise RuntimeError(f"{name} içinde yapay hata")

        return explode


class FailingRepository:
    """Gerçek bir repository'yi sarar; `fail_on` işlemi çağrıldığında RuntimeError fırlatır."""

    def __init__(self, repository: Any, fail_on: str) -> None:
        self._repository = repository
        self._fail_on = fail_on

    @contextmanager
    def transaction(self) -> Iterator[_FailingTransaction]:
        with self._repository.transaction() as tx:
            yield _FailingTransaction(tx, self._fail_on)


class Env:
    """Bir test ortamı: servis, saat ve veri hazırlama/okuma yardımcıları."""

    def __init__(self) -> None:
        self.clock = FixedClock()
        self._counter = 0
        self.service: GamificationService = None  # alt sınıf doldurur

    def __enter__(self) -> "Env":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()

    def close(self) -> None:
        """Kaynakları bırakır (alt sınıflar ezebilir)."""

    # ─── ortak yardımcılar ────────────────────────────────────────
    def next_key(self) -> str:
        self._counter += 1
        return key(self._counter)

    def read(self, pages: Any, *, user: str = USER_1, book: str = BOOK_1,
             idempotency_key: Optional[str] = None, service: Optional[GamificationService] = None,
             reading_log_id: Optional[str] = None) -> ReadingOutcome:
        """Servise bir okuma kaydı gönderir."""
        command = ReadingLogCommand(
            user_id=user, book_id=book, pages_read=pages,
            idempotency_key=idempotency_key or self.next_key(), reading_log_id=reading_log_id)
        return (service or self.service).record_reading(command)

    # ─── alt sınıfların uygulaması ────────────────────────────────
    def seed_user(self, user_id: str = USER_1, **fields: Any) -> None:
        raise NotImplementedError

    def seed_book(self, book_id: str = BOOK_1, pages: int = 1000) -> None:
        raise NotImplementedError

    def update_user(self, user_id: str, **fields: Any) -> None:
        raise NotImplementedError

    def user_state(self, user_id: str = USER_1) -> UserGamificationRecord:
        raise NotImplementedError

    def event_count(self, user_id: str = USER_1) -> int:
        raise NotImplementedError

    def streak_events(self, user_id: str = USER_1) -> List[Tuple[str, str]]:
        raise NotImplementedError

    def completed_books(self, user_id: str = USER_1) -> List[str]:
        raise NotImplementedError

    def snapshot(self) -> Any:
        raise NotImplementedError

    def failing_service(self, fail_on: str) -> GamificationService:
        raise NotImplementedError


class MemoryEnv(Env):
    """Bellek içi repository ile test ortamı."""

    def __init__(self) -> None:
        super().__init__()
        self.repo = MemoryGamificationRepository()
        self.service = GamificationService(self.repo, clock=self.clock)

    def seed_user(self, user_id: str = USER_1, **fields: Any) -> None:
        self.repo.add_user(user_id, UserGamificationRecord(user_id=user_id, **fields))

    def seed_book(self, book_id: str = BOOK_1, pages: int = 1000) -> None:
        self.repo.add_book(book_id, pages)

    def update_user(self, user_id: str, **fields: Any) -> None:
        self.repo.add_user(user_id, replace(self.repo.user_state(user_id), **fields))

    def user_state(self, user_id: str = USER_1) -> UserGamificationRecord:
        return self.repo.user_state(user_id)

    def event_count(self, user_id: str = USER_1) -> int:
        return self.repo.event_count(user_id)

    def streak_events(self, user_id: str = USER_1) -> List[Tuple[str, str]]:
        return self.repo.streak_event_list(user_id)

    def completed_books(self, user_id: str = USER_1) -> List[str]:
        return self.repo.completed_book_ids(user_id)

    def snapshot(self) -> Any:
        return self.repo.snapshot()

    def failing_service(self, fail_on: str) -> GamificationService:
        return GamificationService(FailingRepository(self.repo, fail_on), clock=self.clock)


def new_uuid() -> str:
    return str(uuid.uuid4())


def days_ago(days: int, today: str = "2026-11-20") -> date:
    return date.fromisoformat(today) - timedelta(days=days)


def strip_ids(body: Dict[str, Any]) -> Dict[str, Any]:
    """Karşılaştırmalar için yanıttan rastgele üretilen kimliği çıkarır."""
    return {k: v for k, v in body.items() if k != "reading_log_id"}
