
import uuid

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError

from app.db import Base
from app.db.reading_shelves import UserBook


@pytest.fixture
def database():
    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)

    try:
        yield engine
    finally:
        engine.dispose()


def test_invalid_status_rejected(database):
    with database.begin() as connection:
        with pytest.raises(IntegrityError, match="chk_user_books_status"):
            connection.execute(
                text(
                    "INSERT INTO user_books (user_id, book_id, status) "
                    "VALUES (:user_id, :book_id, :status)"
                ),
                {
                    "user_id": uuid.uuid4().hex,
                    "book_id": uuid.uuid4().hex,
                    "status": "invalid",
                },
            )


def test_finished_at_requires_read_status(database):
    with database.begin() as connection:
        with pytest.raises(IntegrityError, match="chk_user_books_finished_status"):
            connection.execute(
                text(
                    "INSERT INTO user_books "
                    "(user_id, book_id, status, finished_at) "
                    "VALUES (:user_id, :book_id, :status, :finished_at)"
                ),
                {
                    "user_id": uuid.uuid4().hex,
                    "book_id": uuid.uuid4().hex,
                    "status": "reading",
                    "finished_at": "2026-12-14 12:00:00",
                },
            )


def test_finished_at_cannot_precede_started_at(database):
    with database.begin() as connection:
        with pytest.raises(IntegrityError, match="chk_user_books_dates"):
            connection.execute(
                text(
                    "INSERT INTO user_books "
                    "(user_id, book_id, status, started_at, finished_at) "
                    "VALUES (:user_id, :book_id, :status, :started_at, :finished_at)"
                ),
                {
                    "user_id": uuid.uuid4().hex,
                    "book_id": uuid.uuid4().hex,
                    "status": "read",
                    "started_at": "2026-12-14 15:00:00",
                    "finished_at": "2026-12-14 12:00:00",
                },
            )
