
"""Okuma kaydı ile kişisel rafı aynı transaction'da güncelle."""

from contextlib import contextmanager
from typing import Any

from app.services.gamification.models import ReadingEvent
from app.services.gamification.sql_repository import SqlGamificationRepository


class ShelfSyncTransaction:
    def __init__(self, tx: Any) -> None:
        self._tx = tx

    def __getattr__(self, name: str) -> Any:
        return getattr(self._tx, name)

    def insert_event(self, event: ReadingEvent) -> None:
        # Önce gamification kaydını oluştur.
        self._tx.insert_event(event)

        # Kitap tamamlandıysa "read", değilse "reading".
        completed = event.response["book"]["completed"]
        status = "read" if completed else "reading"

        # Rafı aynı veritabanı transaction'ında güncelle.
        self._tx._run(
            """
            INSERT INTO user_books (
                user_id, book_id, status, started_at, finished_at
            )
            VALUES (
                ?, ?, ?, CURRENT_TIMESTAMP,
                CASE WHEN ? = 'read' THEN CURRENT_TIMESTAMP ELSE NULL END
            )
            ON CONFLICT (user_id, book_id) DO UPDATE SET
                status = CASE
                    WHEN user_books.status = 'read'
                         OR excluded.status = 'read'
                    THEN 'read'
                    ELSE 'reading'
                END,
                started_at = COALESCE(
                    user_books.started_at, CURRENT_TIMESTAMP
                ),
                finished_at = CASE
                    WHEN user_books.status = 'read'
                    THEN user_books.finished_at
                WHEN excluded.status = 'read'
                THEN CASE
                    WHEN user_books.started_at > CURRENT_TIMESTAMP
                    THEN user_books.started_at
                    ELSE CURRENT_TIMESTAMP
                END
                ELSE NULL
                END,
                updated_at = CURRENT_TIMESTAMP
            """,
            (event.user_id, event.book_id, status, status),
        )


class ShelfSyncRepository(SqlGamificationRepository):
    @contextmanager
    def transaction(self):
        with super().transaction() as tx:
            yield ShelfSyncTransaction(tx)
