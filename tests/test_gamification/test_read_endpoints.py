"""Oyunlaştırma okuma uçları: ``GET /api/v1/gamification/me`` ve ``GET /api/v1/leaderboard``.

Uygulamanın kendi veritabanı donanımıyla (Alembic göçü) çalışır: SQLite varsayılan,
``TEST_DATABASE_URL`` tanımlıysa PostgreSQL. Zamana bağlı testler okuma servisine sabit
bir saat verir.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.api.gamification import build_read_service
from app.core.auth import passwords
from app.db.models import Book
from app.services.gamification.errors import InvalidRequestError
from app.services.gamification.read_service import GamificationReadService
from app.services.gamification.sql_reader import SqlGamificationReader
from tests.test_books.conftest import *  # noqa: F403  (veritabanı ve uygulama donanımı)
from tests.test_books.conftest import _pg_engine  # noqa: F401
from tests.test_friends.conftest import Member, member_factory  # noqa: F401

ME = "/api/v1/gamification/me"
BOARD = "/api/v1/leaderboard"


@pytest.fixture(autouse=True)
def _fast_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(passwords, "HASH_N", 16384)


@pytest.fixture
def make(member_factory: Callable[[str], Member]) -> Callable[[str], Member]:  # noqa: F811
    return member_factory


def fixed_clock(client: TestClient, engine: Engine, now: datetime) -> None:
    """Okuma servisini sabit saatle yeniden kurar."""
    base = build_read_service(engine)
    reader: SqlGamificationReader = base._reader
    client.app.state.gamification_read_service = GamificationReadService(reader, clock=lambda: now)


def set_state(engine: Engine, user_id: str, **values) -> None:
    """``user_gamification`` satırını oluşturup verilen alanları yazar."""
    uid = uuid.UUID(user_id)
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO user_gamification (user_id) VALUES (:u) ON CONFLICT (user_id) DO NOTHING"),
            {"u": uid if engine.dialect.name == "postgresql" else uid.hex},
        )
        sets = ", ".join(f"{k} = :{k}" for k in values)
        conn.execute(
            text(f"UPDATE user_gamification SET {sets} WHERE user_id = :u"),
            {**values, "u": uid if engine.dialect.name == "postgresql" else uid.hex},
        )


def add_quiz(engine: Engine, user_id: str, xp: int, at: datetime) -> None:
    """Belirli bir zamanda bitmiş bir quiz turu ekler (``completed_at`` elle verilir)."""
    uid = uuid.UUID(user_id)
    pg = engine.dialect.name == "postgresql"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO user_completed_quizzes (user_id, quiz_id, correct_answers, "
                "total_questions, awarded_xp, completed_at) VALUES (:u, :q, 1, 1, :xp, :at)"
            ),
            {
                "u": uid if pg else uid.hex,
                "q": uuid.uuid4() if pg else uuid.uuid4().hex,
                "xp": xp,
                "at": at if pg else at.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            },
        )


def log_pages(client: TestClient, member: Member, book_id, pages: int):
    headers = {**member.auth, "Idempotency-Key": str(uuid.uuid4())}
    res = client.post(
        "/api/v1/reading-logs", json={"book_id": str(book_id), "pages_read": pages}, headers=headers
    )
    assert res.status_code == 200, res.text
    return res.json()


def first_book(session: Session) -> Book:
    return session.scalars(select(Book).order_by(Book.slug)).first()


# --------------------------------------------------------------------------- /gamification/me


def test_me_requires_a_member_session(client: TestClient) -> None:
    assert client.get(ME).status_code == 401
    assert client.get(ME, headers={"Authorization": "Bearer yanlis"}).status_code == 401


def test_me_for_a_new_member_has_the_starting_values(client: TestClient, make) -> None:
    ayse = make("ayse")
    body = client.get(ME, headers=ayse.auth).json()
    assert body["total_xp"] == 0
    assert body["weekly_xp"] == 0
    assert body["level"] == {
        "current": 1,
        "current_level_xp": 0,
        "next_level_xp": 100,
        "xp_to_next_level": 100,
        "progress_pct": 0.0,
    }
    assert body["streak"]["current"] == 0
    assert body["streak"]["freeze_credits"] == 1
    assert body["streak"]["today_counted"] is False
    assert body["stats"] == {"books_completed": 0, "total_pages_read": 0, "quizzes_completed": 0}
    assert len(body["badges"]) == 8
    assert not any(b["earned"] for b in body["badges"])


def test_me_reflects_a_reading_log(client: TestClient, make, seeded: Session) -> None:
    ayse = make("ayse")
    book = first_book(seeded)
    result = log_pages(client, ayse, book.id, 30)

    body = client.get(ME, headers=ayse.auth).json()
    assert body["total_xp"] == result["gamification_state"]["total_xp"] > 0
    assert body["weekly_xp"] == body["total_xp"]
    assert body["streak"]["current"] == 1
    assert body["streak"]["today_counted"] is True
    assert body["today"]["pages_read"] == 30
    assert body["stats"]["total_pages_read"] == 30


def test_quiz_xp_goes_to_the_same_record(client: TestClient, make, seeded: Session) -> None:
    ayse = make("ayse")
    log_pages(client, ayse, first_book(seeded).id, 30)
    before = client.get(ME, headers=ayse.auth).json()

    service = client.app.state.gamification_service
    quiz_id = str(uuid.uuid4())
    first = service.record_quiz(ayse.user_id, quiz_id, 4, 5)
    again = service.record_quiz(ayse.user_id, quiz_id, 4, 5)

    assert first.awarded_xp == 20  # 4 doğru × quiz_xp_per_correct (5)
    assert first.recorded and not again.recorded
    assert again.awarded_xp == 0
    after = client.get(ME, headers=ayse.auth).json()
    assert after["total_xp"] == before["total_xp"] + 20
    assert after["weekly_xp"] == before["weekly_xp"] + 20
    assert after["stats"]["quizzes_completed"] == 1
    assert after["streak"] == before["streak"]  # quiz seriyi etkilemez


def test_streak_is_shown_settled_to_today(client: TestClient, engine: Engine, make) -> None:
    ayse = make("ayse")
    # Çarşamba 2026-12-16 sabahı; son okuma pazar 2026-12-13. Pazartesi freeze yenilenir.
    fixed_clock(client, engine, datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc))
    set_state(
        engine, ayse.user_id, current_streak=5, longest_streak=5, freeze_credits=0,
        streak_settled_through="2026-12-13",
    )
    body = client.get(ME, headers=ayse.auth).json()
    # Pazartesi kaçırıldı: yeni haftanın freeze hakkı harcanır. Salı da kaçırıldı: seri sıfırlanır.
    assert body["streak"]["current"] == 0
    assert body["streak"]["longest"] == 5
    assert body["week_start"] == "2026-12-14"


def test_level_badges_come_from_the_badge_evaluator(client: TestClient, engine: Engine, make) -> None:
    ayse = make("ayse")
    set_state(engine, ayse.user_id, total_xp=1650, current_level=5)
    body = client.get(ME, headers=ayse.auth).json()
    earned = {b["code"] for b in body["badges"] if b["earned"]}
    assert earned == {"rising_star"}
    assert body["level"]["current"] == 5
    assert body["level"]["xp_to_next_level"] == 2500 - 1650
    assert body["weekly_xp"] == 0  # olay kaydı yok: haftalık XP'ye sayılmaz


def test_weekly_xp_starts_on_monday_in_istanbul(client: TestClient, engine: Engine, make) -> None:
    ayse = make("ayse")
    fixed_clock(client, engine, datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc))
    # Pazartesi 2026-12-14 00:00 İstanbul = 2026-12-13 21:00 UTC
    add_quiz(engine, ayse.user_id, 7, datetime(2026, 12, 13, 20, 59, tzinfo=timezone.utc))
    add_quiz(engine, ayse.user_id, 11, datetime(2026, 12, 13, 21, 1, tzinfo=timezone.utc))
    body = client.get(ME, headers=ayse.auth).json()
    assert body["weekly_xp"] == 11


# --------------------------------------------------------------------------- /leaderboard


def _names(res) -> list[str]:
    assert res.status_code == 200, res.text
    return [item["username"] for item in res.json()["items"]]


def test_leaderboard_orders_by_period(client: TestClient, engine: Engine, make) -> None:
    ayse, mert, deniz = make("ayse"), make("mert"), make("deniz")
    fixed_clock(client, engine, datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc))
    set_state(engine, ayse.user_id, total_xp=900)
    set_state(engine, mert.user_id, total_xp=300)
    add_quiz(engine, mert.user_id, 50, datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc))
    add_quiz(engine, deniz.user_id, 10, datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc))

    assert _names(client.get(BOARD, params={"period": "all"})) == ["ayse", "mert", "deniz"]
    weekly = client.get(BOARD, params={"period": "weekly"}).json()
    assert [i["username"] for i in weekly["items"]] == ["mert", "deniz", "ayse"]
    assert [i["weekly_xp"] for i in weekly["items"]] == [50, 10, 0]
    assert [i["rank"] for i in weekly["items"]] == [1, 2, 3]
    assert weekly["week_start"] == "2026-12-14"


# K4: weekly = haftalık XP ↓, güncel seri ↓, toplam XP ↓, user_id ↑
#     all    = toplam XP ↓, güncel seri ↓, user_id ↑
WED = datetime(2026, 12, 16, 9, 0, tzinfo=timezone.utc)  # Çarşamba; hafta 2026-12-14'te başlar
THIS_WEEK = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc)


def live_streak(engine: Engine, member: Member, days: int, **values) -> None:
    """Dün (2026-12-15) dahil işlenmiş, bugün geçerli bir seri yazar."""
    set_state(engine, member.user_id, current_streak=days, longest_streak=days,
              streak_settled_through="2026-12-15", **values)


def by_id(*members: Member) -> list[str]:
    return [m.username for m in sorted(members, key=lambda m: uuid.UUID(m.user_id).int)]


def test_weekly_tie_on_xp_is_broken_by_streak(client: TestClient, engine: Engine, make) -> None:
    ayse, mert = make("ayse"), make("mert")
    fixed_clock(client, engine, WED)
    live_streak(engine, ayse, 2, total_xp=500)
    live_streak(engine, mert, 6, total_xp=100)
    for m in (ayse, mert):
        add_quiz(engine, m.user_id, 30, THIS_WEEK)
    weekly = client.get(BOARD, params={"period": "weekly"}).json()["items"]
    # Toplam XP'de ayşe önde olsa da seri, toplam XP'den önce gelir.
    assert [i["username"] for i in weekly] == ["mert", "ayse"]
    assert [i["current_streak"] for i in weekly] == [6, 2]


def test_weekly_tie_on_xp_and_streak_is_broken_by_total_xp(client: TestClient, engine: Engine, make) -> None:
    ayse, mert = make("ayse"), make("mert")
    fixed_clock(client, engine, WED)
    live_streak(engine, ayse, 3, total_xp=200)
    live_streak(engine, mert, 3, total_xp=800)
    for m in (ayse, mert):
        add_quiz(engine, m.user_id, 30, THIS_WEEK)
    assert _names(client.get(BOARD, params={"period": "weekly"})) == ["mert", "ayse"]


def test_full_tie_is_broken_by_user_id_and_is_stable(client: TestClient, engine: Engine, make) -> None:
    members = [make(name) for name in ("zeynep", "ali", "mert", "deniz")]
    fixed_clock(client, engine, WED)
    for m in members:
        live_streak(engine, m, 2, total_xp=300)
        add_quiz(engine, m.user_id, 30, THIS_WEEK)
    expected = by_id(*members)  # kullanıcı adına göre değil, user_id'ye göre
    for _ in range(3):
        assert _names(client.get(BOARD, params={"period": "weekly"})) == expected
        assert _names(client.get(BOARD, params={"period": "all"})) == expected


def test_all_tie_on_total_xp_is_broken_by_streak(client: TestClient, engine: Engine, make) -> None:
    ayse, mert = make("ayse"), make("mert")
    fixed_clock(client, engine, WED)
    live_streak(engine, ayse, 1, total_xp=400)
    live_streak(engine, mert, 4, total_xp=400)
    add_quiz(engine, ayse.user_id, 90, THIS_WEEK)  # haftalık XP "all" sıralamasını etkilemez
    assert _names(client.get(BOARD, params={"period": "all"})) == ["mert", "ayse"]


def test_stale_streak_counts_as_zero_like_the_profile(client: TestClient, engine: Engine, make) -> None:
    eski, yeni = make("eski"), make("yeni")
    fixed_clock(client, engine, WED)
    # Saklanan seri 9 ama son işlenen gün pazar: pazartesi freeze harcanır, salı kaçırılır → 0.
    set_state(engine, eski.user_id, total_xp=400, current_streak=9, longest_streak=9,
              freeze_credits=0, streak_settled_through="2026-12-13")
    live_streak(engine, yeni, 1, total_xp=400)
    items = client.get(BOARD, params={"period": "all"}).json()["items"]
    assert [i["username"] for i in items] == ["yeni", "eski"]  # eskimiş 9, güncel 1'in önüne geçmez
    board = {i["username"]: i["current_streak"] for i in items}
    for m in (eski, yeni):
        assert board[m.username] == client.get(ME, headers=m.auth).json()["streak"]["current"]
    assert board == {"eski": 0, "yeni": 1}


def test_streak_kept_by_a_freeze_matches_the_profile(client: TestClient, engine: Engine, make) -> None:
    """Seri yalnızca 'bugün/dün okudu mu' ile değil, profildeki gibi freeze kuralıyla hesaplanır."""
    ayse, mert = make("ayse"), make("mert")
    fixed_clock(client, engine, datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc))  # salı
    # Son işlenen gün cumartesi; pazar freeze ile, pazartesi yeni haftanın freeze'iyle kurtarılır.
    set_state(engine, ayse.user_id, total_xp=400, current_streak=4, longest_streak=4,
              freeze_credits=1, streak_settled_through="2026-12-12")
    set_state(engine, mert.user_id, total_xp=400, current_streak=2, longest_streak=2,
              streak_settled_through="2026-12-14")
    items = client.get(BOARD, params={"period": "all"}).json()["items"]
    profile = client.get(ME, headers=ayse.auth).json()["streak"]["current"]
    # İki gün okumadı ama seri freeze'lerle korundu: "bugün/dün" kuralı burada 0 derdi.
    assert profile == 4
    assert {i["username"]: i["current_streak"] for i in items} == {"ayse": 4, "mert": 2}
    assert [i["username"] for i in items] == ["ayse", "mert"]


def test_paging_through_ties_never_repeats_a_member(client: TestClient, engine: Engine, make) -> None:
    members = [make(f"okur{i}") for i in range(7)]
    fixed_clock(client, engine, WED)
    for m in members[:4]:
        set_state(engine, m.user_id, total_xp=100)  # dört kişi eşit, üçü 0 XP'de eşit
    full = _names(client.get(BOARD, params={"period": "all", "size": 50}))
    paged: list[str] = []
    for page in (1, 2, 3, 4):
        paged += _names(client.get(BOARD, params={"period": "all", "page": page, "size": 2}))
    assert len(paged) == len(set(paged)) == 7
    assert paged == full


def test_leaderboard_is_paged(client: TestClient, engine: Engine, make) -> None:
    for i, name in enumerate(["okur1", "okur2", "okur3", "okur4", "okur5"]):
        set_state(engine, make(name).user_id, total_xp=100 * (5 - i))
    res = client.get(BOARD, params={"period": "all", "page": 2, "size": 2}).json()
    assert res["total"] == 5
    assert [i["username"] for i in res["items"]] == ["okur3", "okur4"]
    assert [i["rank"] for i in res["items"]] == [3, 4]
    last = client.get(BOARD, params={"period": "all", "page": 3, "size": 2}).json()
    assert [i["username"] for i in last["items"]] == ["okur5"]


def test_leaderboard_marks_the_viewer(client: TestClient, make) -> None:
    ayse, _ = make("ayse"), make("mert")
    items = client.get(BOARD, headers=ayse.auth).json()["items"]
    assert {i["username"]: i["is_me"] for i in items} == {"ayse": True, "mert": False}
    assert not any(i["is_me"] for i in client.get(BOARD).json()["items"])


def test_blocked_readers_are_hidden_both_ways(client: TestClient, make) -> None:
    ayse, mert, deniz = make("ayse"), make("mert"), make("deniz")
    res = client.post("/api/v1/friends/blocks", json={"username": "mert"}, headers=ayse.auth)
    assert res.status_code == 201, res.text

    assert sorted(_names(client.get(BOARD, headers=ayse.auth))) == ["ayse", "deniz"]
    assert sorted(_names(client.get(BOARD, headers=mert.auth))) == ["deniz", "mert"]
    assert sorted(_names(client.get(BOARD, headers=deniz.auth))) == ["ayse", "deniz", "mert"]
    assert client.get(BOARD, headers=ayse.auth).json()["total"] == 2
    assert sorted(_names(client.get(BOARD))) == ["ayse", "deniz", "mert"]


def test_inactive_members_are_not_listed(client: TestClient, engine: Engine, make) -> None:
    make("ayse")
    make("mert")
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = :f WHERE username = 'mert'"), {"f": False})
    assert _names(client.get(BOARD)) == ["ayse"]


def _befriend(client: TestClient, a: Member, b: Member) -> None:
    """a istek gönderir, b de gönderince istek kabul edilir."""
    for sender, target in ((a, b), (b, a)):
        res = client.post("/api/v1/friends/requests", json={"username": target.username}, headers=sender.auth)
        assert res.status_code in (200, 201), res.text


FRIENDS = {"scope": "friends"}


def test_friends_board_lists_only_me_and_accepted_friends(client: TestClient, make) -> None:
    ayse, mert, deniz = make("ayse"), make("mert"), make("deniz")
    make("cem")
    _befriend(client, ayse, mert)
    res = client.post("/api/v1/friends/requests", json={"username": "deniz"}, headers=ayse.auth)
    assert res.status_code == 201, res.text  # bekleyen istek arkadaşlık sayılmaz

    body = client.get(BOARD, params=FRIENDS, headers=ayse.auth).json()
    assert sorted(i["username"] for i in body["items"]) == ["ayse", "mert"]
    assert body["total"] == 2
    assert [i["rank"] for i in body["items"]] == [1, 2]
    # İlişki iki yönlüdür; bekleyen isteğin alıcısı yalnızca kendini görür.
    assert sorted(_names(client.get(BOARD, params=FRIENDS, headers=mert.auth))) == ["ayse", "mert"]
    assert _names(client.get(BOARD, params=FRIENDS, headers=deniz.auth)) == ["deniz"]
    # Varsayılan kapsam değişmedi.
    assert client.get(BOARD, headers=ayse.auth).json()["total"] == 4


def test_friends_board_keeps_period_order_and_paging(client: TestClient, engine: Engine, make) -> None:
    ayse, mert, cem = make("ayse"), make("mert"), make("cem")
    _befriend(client, ayse, mert)
    set_state(engine, ayse.user_id, total_xp=100)
    set_state(engine, mert.user_id, total_xp=500)
    set_state(engine, cem.user_id, total_xp=900)

    params = {**FRIENDS, "period": "all", "size": 1}
    first = client.get(BOARD, params=params, headers=ayse.auth).json()
    second = client.get(BOARD, params={**params, "page": 2}, headers=ayse.auth).json()
    assert [(i["username"], i["rank"]) for i in first["items"] + second["items"]] == [("mert", 1), ("ayse", 2)]
    assert first["total"] == 2


def test_friends_board_drops_blocked_and_inactive(client: TestClient, engine: Engine, make) -> None:
    ayse, mert, deniz = make("ayse"), make("mert"), make("deniz")
    _befriend(client, ayse, mert)
    _befriend(client, ayse, deniz)
    res = client.post("/api/v1/friends/blocks", json={"username": "mert"}, headers=ayse.auth)
    assert res.status_code == 201, res.text
    with engine.begin() as conn:
        conn.execute(text("UPDATE users SET is_active = :f WHERE username = 'deniz'"), {"f": False})

    assert _names(client.get(BOARD, params=FRIENDS, headers=ayse.auth)) == ["ayse"]
    assert _names(client.get(BOARD, params=FRIENDS, headers=mert.auth)) == ["mert"]


def test_friends_scope_needs_a_viewer_below_the_api(engine: Engine) -> None:
    """API 401 döndürür; servis ve depo da görensiz arkadaş listesi üretmez."""
    base = build_read_service(engine)
    with pytest.raises(InvalidRequestError):
        base.leaderboard("weekly", 1, 20, None, friends_only=True)
    with pytest.raises(ValueError, match="viewer_id"):
        base._reader.leaderboard_rows(
            week_start=date(2026, 12, 14), week_start_utc=datetime(2026, 12, 13, 21, tzinfo=timezone.utc),
            viewer_id=None, friends_only=True,
        )


def test_friends_board_requires_a_member(client: TestClient) -> None:
    res = client.get(BOARD, params=FRIENDS)
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "unauthorized"


@pytest.mark.parametrize(
    "params",
    [{"period": "monthly"}, {"size": 0}, {"size": 51}, {"page": 0}, {"scope": "everyone"}],
)
def test_leaderboard_rejects_bad_parameters(client: TestClient, params: dict) -> None:
    assert client.get(BOARD, params=params).status_code == 422


def test_week_start_is_a_date() -> None:
    from app.services.gamification.read_service import _week_of

    monday, utc = _week_of(date(2026, 12, 20), "Europe/Istanbul")
    assert monday == date(2026, 12, 14)
    assert utc == datetime(2026, 12, 13, 21, 0, tzinfo=timezone.utc)
    assert monday + timedelta(days=6) == date(2026, 12, 20)
