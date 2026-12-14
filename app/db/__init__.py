"""Veritabanı katmanı (SQLAlchemy 2). Şema değişiklikleri Alembic ile yapılır."""

from app.db.base import Base, make_engine, make_session_factory
from app.db.friends import Friendship
from app.db.models import Book
from app.db.users import User, UserSession

__all__ = [
    "Base",
    "Book",
    "Friendship",
    "User",
    "UserSession",
    "make_engine",
    "make_session_factory",
]
