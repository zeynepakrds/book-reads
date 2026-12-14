"""Veritabanı katmanı (SQLAlchemy 2). Şema değişiklikleri Alembic ile yapılır."""

from app.db.base import Base, make_engine, make_session_factory
from app.db.models import Book
from app.db.users import User, UserSession
from app.db.reading_shelves import UserBook

__all__ = [
    "Base",
    "Book",
    "User",
    "UserBook",
    "UserSession",
    "make_engine",
    "make_session_factory"
]
