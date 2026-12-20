"""Kitap ve üyelik API'si test donanımı.

Varsayılan olarak her test kendi SQLite veritabanını kullanır. ``TEST_DATABASE_URL``
tanımlıysa (CI'da PostgreSQL), şema Alembic göçüyle kurulur ve her testten sonra
tablo boşaltılır.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.core.books.google_books import GoogleBooksClient
from app.db.base import make_engine, make_session_factory
from app.main import create_app
from tests.test_books.helpers import FakeGoogle

ROOT = Path(__file__).resolve().parents[2]
ADMIN_TOKEN = "test-admin-token"
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
#: Silme sırası: önce yabancı anahtarla bağlı tablolar.
GAMIFICATION_TABLES = (
    "user_completed_quizzes",
    "user_completed_books",
    "gamification_reading_events",
    "streak_events",
    "user_daily_progress",
    "user_gamification",
)
#: Quiz ve yorum tabloları (göç 0006): kitaplara ve üyelere bağlı, onlardan önce silinir.
CONTENT_TABLES = ("quiz_attempts", "comments", "quiz_questions")
#: Arkadaşlık ve raf tabloları da üyelere/kitaplara bağlıdır. Listede olmazlarsa test
#: klasörleri tek PostgreSQL veritabanında birlikte çalıştırılınca (``pytest tests``)
#: ``users`` tablosu silinemez.
SOCIAL_TABLES = ("friendships", "user_books")
DATA_TABLES = (*GAMIFICATION_TABLES, *CONTENT_TABLES, *SOCIAL_TABLES, "user_sessions", "users", "books")


def alembic_config(url: str) -> Config:
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["url"] = url
    return cfg


# --------------------------------------------------------------------------- veritabanı


@pytest.fixture(scope="session")
def _pg_engine() -> Iterator[Engine | None]:
    if not TEST_DATABASE_URL:
        yield None
        return
    engine = make_engine(TEST_DATABASE_URL)
    with engine.begin() as conn:
        for table in (*DATA_TABLES, "alembic_version"):
            conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
    command.upgrade(alembic_config(TEST_DATABASE_URL), "head")
    yield engine
    command.downgrade(alembic_config(TEST_DATABASE_URL), "base")
    engine.dispose()


@pytest.fixture
def db_url(tmp_path: Path) -> str:
    return TEST_DATABASE_URL or f"sqlite:///{(tmp_path / 'test.db').as_posix()}"


@pytest.fixture
def engine(_pg_engine: Engine | None, db_url: str) -> Iterator[Engine]:
    if _pg_engine is not None:
        yield _pg_engine
        with _pg_engine.begin() as conn:
            for table in DATA_TABLES:
                conn.execute(text(f"DELETE FROM {table}"))
        return
    command.upgrade(alembic_config(db_url), "head")
    eng = make_engine(db_url)
    yield eng
    eng.dispose()


@pytest.fixture
def session_factory(engine: Engine) -> sessionmaker[Session]:
    return make_session_factory(engine)


@pytest.fixture
def session(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    with session_factory() as s:
        yield s


# --------------------------------------------------------------------------- Google sahtesi


@pytest.fixture
def fake_google() -> FakeGoogle:
    return FakeGoogle()


@pytest.fixture
def google_client(fake_google: FakeGoogle) -> Iterator[GoogleBooksClient]:
    client = GoogleBooksClient("secret-test-key", transport=httpx.MockTransport(fake_google))
    yield client
    client.close()


# --------------------------------------------------------------------------- uygulama


@pytest.fixture
def settings(db_url: str) -> Settings:
    return Settings(database_url=db_url, admin_token=ADMIN_TOKEN)


@pytest.fixture
def client(settings: Settings, engine: Engine, google_client: GoogleBooksClient) -> Iterator[TestClient]:
    app = create_app(settings, engine=engine, google=google_client)
    app.state.login_failure_delay = 0
    with TestClient(app) as c:
        yield c


@pytest.fixture
def admin() -> dict[str, str]:
    return {"Authorization": f"Bearer {ADMIN_TOKEN}"}


@pytest.fixture
def seeded(session: Session) -> Session:
    """Web'deki 8 kitapla doldurulmuş katalog."""
    from app.scripts.seed_books import load_seed, seed

    seed(session, load_seed())
    return session
