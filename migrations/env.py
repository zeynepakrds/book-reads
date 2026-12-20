"""Alembic ortamı. Adres önceliği: ``-x url=...`` > ``DATABASE_URL`` > geliştirme varsayılanı."""

from __future__ import annotations

from alembic import context
from sqlalchemy import pool

from app.config import get_settings
from app.db import content, friends, models, reading_shelves, users  # noqa: F401  (tabloları Base.metadata'ya kaydeder)
from app.db.base import Base, make_engine

config = context.config
target_metadata = Base.metadata


def _url() -> str:
    x_url = context.get_x_argument(as_dictionary=True).get("url")
    return x_url or config.attributes.get("url") or get_settings().database_url


def run_migrations_offline() -> None:
    context.configure(url=_url(), target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:  # testler hazır bağlantı verebilir
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = make_engine(_url(), poolclass=pool.NullPool)
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
