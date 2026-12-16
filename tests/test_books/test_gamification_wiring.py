"""Oyunlaştırma ucunun uygulamaya bağlanması: Alembic göçü, kimlik, depo ve hız sınırı.

Servisin kuralları ``tests/test_gamification`` altında test edilir; burada yalnızca
backend tarafındaki bağlantı denetlenir. Testler SQLite'ta ve ``TEST_DATABASE_URL``
tanımlıysa PostgreSQL'de aynı şekilde çalışır.
"""

from __future__ import annotations

import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api import gamification as wiring
from app.config import Settings
from app.core.auth import passwords
from app.core.rate_limit import SlidingWindowLimiter
from app.db.base import make_engine
from app.db.models import Book
from app.db.users import User
from app.main import create_app
from tests.test_books.conftest import (
    ADMIN_TOKEN,
    GAMIFICATION_TABLES,
    ROOT,
    alembic_config,
)

URL = "/api/v1/reading-logs"
SQL_FILE = ROOT / "db" / "migrations" / "005_gamification.sql"
PW = "Kitap-kurdu 2026"


@pytest.fixture(autouse=True)
def _fast_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passwords, "HASH_N", 16384)


def member(c: TestClient, username: str = "okur") -> dict[str, str]:
    r = c.post(
        "/api/v1/auth/register",
        json={
            "username": username,
            "email": f"{username}@example.com",
            "password": PW,
            "accept_terms": True,
        },
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['session']['token']}"}


def book(session: Session, slug: str) -> Book:
    return session.scalars(select(Book).where(Book.slug == slug)).one()


def log(c: TestClient, headers: dict, book_id, pages: int, key: str | None = None):
    h = dict(headers)
    if key is not False:
        h["Idempotency-Key"] = key or str(uuid.uuid4())
    return c.post(URL, json={"book_id": str(book_id), "pages_read": pages}, headers=h)


def gamification_state(engine: Engine) -> tuple:
    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT total_xp, current_level, current_streak FROM user_gamification"
            )
        ).one()


# --------------------------------------------------------------------------- şema


def sql_file_tables() -> dict[str, dict[str, bool]]:
    """``005_gamification.sql`` içindeki tablolar: {tablo: {sütun: NOT NULL mu}}."""
    skipped = ("--", "CONSTRAINT", "PRIMARY KEY", "UNIQUE", "CHECK", "FOREIGN KEY")
    tables: dict[str, dict[str, bool]] = {}
    sql = SQL_FILE.read_text(encoding="utf-8")
    for name, body in re.findall(
        r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", sql, re.S
    ):
        columns = {}
        for line in body.splitlines():
            line = line.strip().rstrip(",")
            if line and not line.upper().startswith(skipped):
                columns[line.split()[0]] = (
                    "NOT NULL" in line.upper() or "PRIMARY KEY" in line
                )
        tables[name] = columns
    return tables


def test_alembic_schema_matches_the_sql_file(engine: Engine) -> None:
    expected = sql_file_tables()
    assert set(expected) == set(GAMIFICATION_TABLES)
    insp = inspect(engine)
    pk_columns = {
        t: set(insp.get_pk_constraint(t)["constrained_columns"]) for t in expected
    }
    for table, columns in expected.items():
        actual = {c["name"]: not c["nullable"] for c in insp.get_columns(table)}
        assert set(actual) == set(columns), table
        for column, not_null in columns.items():
            if column not in pk_columns[table]:
                assert actual[column] == not_null, f"{table}.{column}"


def test_alembic_schema_has_the_same_keys_and_indexes(engine: Engine) -> None:
    sql = SQL_FILE.read_text(encoding="utf-8")
    insp = inspect(engine)
    for table in GAMIFICATION_TABLES:
        for fk in insp.get_foreign_keys(table):
            column = fk["constrained_columns"][0]
            target = fk["referred_table"]
            rule = "CASCADE" if target == "users" else "RESTRICT"
            assert (
                f"{column} UUID NOT NULL REFERENCES {target}(id) ON DELETE {rule}"
                in sql
                or (
                    f"{column} UUID PRIMARY KEY REFERENCES {target}(id) ON DELETE {rule}"
                    in sql
                )
            ), f"{table}.{column}"
            assert (fk.get("options") or {}).get("ondelete", "").upper() == rule
    code = "\n".join(
        line for line in sql.splitlines() if not line.lstrip().startswith("--")
    )
    sql_fks = len(re.findall(r"REFERENCES (users|books)\(id\)", code))
    assert sum(len(insp.get_foreign_keys(t)) for t in GAMIFICATION_TABLES) == sql_fks
    for name in re.findall(r"CREATE INDEX IF NOT EXISTS (\w+) ON (\w+)", sql):
        assert name[0] in {i["name"] for i in insp.get_indexes(name[1])}
    for name in re.findall(r"CONSTRAINT (uq_\w+) UNIQUE", sql):
        table = next(
            t
            for t in GAMIFICATION_TABLES
            if name in {u["name"] for u in insp.get_unique_constraints(t)}
        )
        assert table


def test_downgrade_and_upgrade_again(tmp_path: Path) -> None:
    url = f"sqlite:///{(tmp_path / 'g.db').as_posix()}"
    cfg = alembic_config(url)
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "0003_users_and_sessions")
    eng = make_engine(url)
    assert not set(GAMIFICATION_TABLES) & set(inspect(eng).get_table_names())
    eng.dispose()
    command.upgrade(cfg, "head")
    command.downgrade(cfg, "base")
    eng = make_engine(url)
    assert inspect(eng).get_table_names() == ["alembic_version"]
    eng.dispose()


# --------------------------------------------------------------------------- uç


def test_reading_log_flow(client: TestClient, seeded: Session, engine: Engine) -> None:
    h = member(client)
    prens = book(seeded, "kucuk-prens")
    key = str(uuid.uuid4())

    first = log(client, h, prens.id, 35, key)
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["status"] == "success" and body["earned_xp"] > 0
    assert gamification_state(engine)[0] == body["earned_xp"]

    again = log(client, h, prens.id, 35, key)
    assert again.status_code == 200 and again.json() == body
    assert again.headers["Idempotent-Replayed"] == "true"
    assert gamification_state(engine)[0] == body["earned_xp"]

    conflict = log(client, h, prens.id, 10, key)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_key_reused"


def test_finishing_a_book_blocks_more_logs(client: TestClient, seeded: Session) -> None:
    h = member(client)
    prens = book(seeded, "kucuk-prens")
    done = log(client, h, prens.id, prens.page_count)
    assert done.status_code == 200, done.text
    assert done.json()["leveled_up"] is True
    again = log(client, h, prens.id, 1)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "book_already_completed"


@pytest.mark.parametrize(
    ("pages", "key", "status", "code", "loc"),
    [
        (5, False, 400, "idempotency_key_required", ["header", "Idempotency-Key"]),
        (5, "abc", 400, "idempotency_key_invalid", ["header", "Idempotency-Key"]),
        (0, None, 422, "validation_error", ["body", "pages_read"]),
        (5000, None, 422, "validation_error", ["body", "pages_read"]),
    ],
)
def test_validation_errors_use_the_common_error_body(
    client: TestClient, seeded: Session, pages, key, status, code, loc
) -> None:
    h = member(client)
    r = log(client, h, book(seeded, "1984").id, pages, key)
    assert r.status_code == status, r.text
    assert set(r.json()) == {"error"}
    err = r.json()["error"]
    assert err["code"] == code and err["details"][0]["loc"] == loc


def test_unknown_book_and_too_many_pages(client: TestClient, seeded: Session) -> None:
    h = member(client)
    missing = log(client, h, uuid.uuid4(), 5)
    assert (
        missing.status_code == 404
        and missing.json()["error"]["code"] == "book_not_found"
    )
    prens = book(seeded, "kucuk-prens")
    over = log(client, h, prens.id, prens.page_count + 1)
    assert over.status_code == 422
    assert over.json()["error"]["code"] == "pages_exceed_book_length"


def test_user_id_comes_only_from_the_session(
    client: TestClient, seeded: Session, engine: Engine
) -> None:
    h = member(client)
    other = member(client, "baska_okur")
    r = client.post(
        URL,
        json={"book_id": str(book(seeded, "1984").id), "pages_read": 5, "user_id": "x"},
        headers={**h, "Idempotency-Key": str(uuid.uuid4())},
    )
    assert r.status_code == 422
    assert log(client, other, book(seeded, "1984").id, 5).status_code == 200
    me = seeded.scalars(select(User).where(User.username == "baska_okur")).one()
    with engine.connect() as conn:
        owner = conn.execute(
            text("SELECT user_id FROM gamification_reading_events")
        ).scalar()
    assert uuid.UUID(str(owner)) == me.id


@pytest.mark.parametrize("header", [None, "Bearer yanlis", f"Bearer {ADMIN_TOKEN}"])
def test_requires_a_member_session(client: TestClient, seeded: Session, header) -> None:
    h = {"Authorization": header} if header else {}
    r = log(client, h, book(seeded, "1984").id, 5)
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_admin_session_is_not_a_member(client: TestClient, seeded: Session) -> None:
    member(client, "ayse_okur")
    from app.services import auth as svc

    svc.set_role(seeded, "ayse_okur", "admin")
    r = client.post(
        "/api/v1/admin/login", json={"identifier": "ayse_okur", "password": PW}
    )
    assert r.status_code == 200, r.text
    admin = {"Authorization": f"Bearer {r.json()['session']['token']}"}
    assert log(client, admin, book(seeded, "1984").id, 5).status_code == 401


def test_rate_limit_per_member(client: TestClient, seeded: Session) -> None:
    client.app.state.reading_log_limiter = SlidingWindowLimiter(2, 60)
    h = member(client)
    other = member(client, "ikinci")
    bid = book(seeded, "sefiller").id
    assert [log(client, h, bid, 1).status_code for _ in range(2)] == [200, 200]
    blocked = log(client, h, bid, 1)
    assert blocked.status_code == 429
    assert blocked.json()["error"]["code"] == "too_many_attempts"
    assert int(blocked.headers["Retry-After"]) >= 1
    assert log(client, other, bid, 1).status_code == 200


def test_concurrent_requests_are_each_applied_once(
    client: TestClient, seeded: Session, engine: Engine
) -> None:
    h = member(client)
    bid = book(seeded, "sefiller").id
    keys = [str(uuid.uuid4()) for _ in range(6)] + [
        "9b2f8f0e-0000-4000-8000-000000000001"
    ] * 4
    with ThreadPoolExecutor(5) as pool:
        statuses = list(pool.map(lambda k: log(client, h, bid, 2, k).status_code, keys))
    assert statuses == [200] * 10
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT COUNT(*) FROM gamification_reading_events")
        ).scalar()
    assert rows == 7


def test_deleting_a_user_removes_gamification_rows_but_books_are_protected(
    client: TestClient, seeded: Session, engine: Engine
) -> None:
    h = member(client)
    prens = book(seeded, "kucuk-prens")
    assert log(client, h, prens.id, prens.page_count).status_code == 200

    with pytest.raises(IntegrityError):
        seeded.execute(delete(Book).where(Book.id == prens.id))
        seeded.commit()
    seeded.rollback()

    seeded.execute(delete(User).where(User.username == "okur"))
    seeded.commit()
    with engine.connect() as conn:
        for table in GAMIFICATION_TABLES:
            assert conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0, (
                table
            )


def test_cors_allows_the_idempotency_header(db_url: str, engine: Engine) -> None:
    settings = Settings(database_url=db_url, cors_origins=("http://localhost:3000",))
    with TestClient(create_app(settings, engine=engine)) as c:
        r = c.options(
            URL,
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
            },
        )
    assert r.status_code == 200
    assert "idempotency-key" in r.headers["access-control-allow-headers"].lower()


# --------------------------------------------------------------------------- SQLite bağdaştırıcısı


def test_sqlite_uuid_conversion_round_trips() -> None:
    value = uuid.uuid4()
    assert wiring._to_db(str(value)) == value.hex
    assert wiring._to_db(str(value).upper()) == value.hex
    assert wiring._from_db(value.hex) == str(value)
    for untouched in ("kitap", 5, None, "0" * 31, value.hex.upper()):
        assert wiring._to_db(untouched) == untouched
        assert wiring._from_db(untouched) == untouched


def test_build_service_uses_the_engine_dialect(engine: Engine) -> None:
    service = wiring.build_service(engine)
    repo = service._repository  # noqa: SLF001 - yalnızca test
    assert repo._dialect == engine.dialect.name  # noqa: SLF001
