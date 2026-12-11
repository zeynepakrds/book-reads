"""Veritabanı katmanı (SQLAlchemy 2). Şema değişiklikleri Alembic ile yapılır."""

from app.db.base import Base, make_engine, make_session_factory
from app.db.models import Book

__all__ = ["Base", "Book", "make_engine", "make_session_factory"]
