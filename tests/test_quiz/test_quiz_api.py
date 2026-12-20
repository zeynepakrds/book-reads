"""Quiz uçları: sunucu saatiyle süre, tek seferlik cevap, puan ve oyunlaştırma XP'si."""

from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.db.content import QuizQuestion
from app.services import quiz as quiz_svc

QUIZ = "/api/v1/quiz"


def start(client: TestClient, member, slug: str = "1984", mode: str = "tek"):
    return client.post(f"{QUIZ}/attempts", json={"book_slug": slug, "mode": mode}, headers=member.auth)


def answer(client: TestClient, member, attempt_id: str, question_id: str, choice: int):
    return client.post(
        f"{QUIZ}/attempts/{attempt_id}/answers",
        json={"question_id": question_id, "choice": choice},
        headers=member.auth,
    )


def nxt(client: TestClient, member, attempt_id: str):
    return client.post(f"{QUIZ}/attempts/{attempt_id}/next", headers=member.auth)


def correct_of(session: Session, question_id: str) -> int:
    return session.get(QuizQuestion, uuid.UUID(question_id)).correct_index


def play_perfect(client: TestClient, content: Session, member, slug: str = "1984", mode: str = "tek") -> dict:
    """Bir turu baştan sona tam doğru oynar; bitiş özetini döner."""
    started = start(client, member, slug, mode)
    assert started.status_code == 201, started.text
    attempt = started.json()["attempt_id"]
    for i, q in enumerate(started.json()["questions"]):
        if i:
            nxt(client, member, attempt)
        res = answer(client, member, attempt, q["id"], correct_of(content, q["id"])).json()
    assert res["done"] is True
    return res["summary"]


def total_xp(client: TestClient, member) -> int:
    return client.get("/api/v1/gamification/me", headers=member.auth).json()["total_xp"]


# --------------------------------------------------------------------------- sorular


def test_public_questions_never_contain_the_answer(client: TestClient, content: Session) -> None:
    items = client.get(f"{QUIZ}/questions", params={"book": "1984"}).json()["items"]
    assert len(items) == 4
    assert items[0]["text"] == "Romanın ana karakterinin adı nedir?"
    for item in items:
        assert set(item) == {"id", "book_slug", "text", "options"}
    everything = client.get(f"{QUIZ}/questions").json()["items"]
    assert len(everything) == 32


def test_question_counts(client: TestClient, content: Session) -> None:
    counts = client.get(f"{QUIZ}/questions/counts").json()
    assert counts["1984"] == 4
    assert sum(counts.values()) == 32


# --------------------------------------------------------------------------- tur


def test_starting_requires_a_member(client: TestClient, content: Session) -> None:
    res = client.post(f"{QUIZ}/attempts", json={"book_slug": "1984", "mode": "tek"})
    assert res.status_code == 401


def test_unknown_book_or_book_without_questions(client: TestClient, content: Session, ayse, engine) -> None:
    assert start(client, ayse, "yok-boyle-kitap").status_code == 404
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM quiz_questions"))
    res = start(client, ayse)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "no_questions"


def test_full_round_awards_engine_xp_not_score_based_xp(
    client: TestClient, content: Session, ayse, clock
) -> None:
    started = start(client, ayse).json()
    assert started["seconds_per_question"] == 20
    questions = started["questions"]
    attempt = started["attempt_id"]

    total_score = 0
    for index, q in enumerate(questions):
        if index:
            assert nxt(client, ayse, attempt).json() == {"ok": True}
        clock.advance(2)
        right = correct_of(content, q["id"])
        choice = right if index < 3 else (right + 1) % 4  # 3 doğru, 1 yanlış
        res = answer(client, ayse, attempt, q["id"], choice).json()
        assert res["correct"] is (index < 3)
        assert res["correct_index"] == right
        assert res["explanation"]
        total_score += res["points"]
        assert res["score"] == total_score
        assert res["done"] is (index == 3)

    summary = res["summary"]
    assert summary["correct_count"] == 3 and summary["total"] == 4
    assert summary["xp_gained"] == 15  # 3 doğru × 5 XP (config/gamification.yaml)
    assert summary["xp_already_awarded"] is False
    assert summary["total_xp"] == 15
    assert summary["score"] == total_score  # puan yalnızca gösterim
    assert summary["streak"] == 0  # quiz seriyi etkilemez
    assert summary["new_badges"] == []

    me = client.get("/api/v1/gamification/me", headers=ayse.auth).json()
    assert me["total_xp"] == 15
    assert me["stats"]["quizzes_completed"] == 1


def test_points_follow_the_web_formula(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse).json()
    q = started["questions"][0]
    clock.advance(1.5 + 4.2)  # payın üstünde 4,2 sn: 4 tam saniye düşer
    res = answer(client, ayse, started["attempt_id"], q["id"], correct_of(content, q["id"])).json()
    assert res["points"] == 100 + (20 - 4) * 2


def test_each_question_can_be_answered_once(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse).json()
    attempt, q = started["attempt_id"], started["questions"][0]
    assert answer(client, ayse, attempt, q["id"], 0).status_code == 200
    again = answer(client, ayse, attempt, q["id"], 1)
    assert again.status_code == 409
    assert again.json()["error"]["code"] == "already_answered"


def test_questions_cannot_be_skipped(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse).json()
    res = answer(client, ayse, started["attempt_id"], started["questions"][2]["id"], 0)
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "out_of_order"


def test_next_question_does_not_restart_a_running_timer(
    client: TestClient, content: Session, ayse, clock
) -> None:
    started = start(client, ayse).json()
    attempt, questions = started["attempt_id"], started["questions"]
    answer(client, ayse, attempt, questions[0]["id"], 0)
    nxt(client, ayse, attempt)
    clock.advance(30)
    nxt(client, ayse, attempt)  # süreyi sıfırlamaya çalışmak işe yaramaz
    q = questions[1]
    res = answer(client, ayse, attempt, q["id"], correct_of(content, q["id"])).json()
    assert res["correct"] is False and res["points"] == 0


def test_timeout_is_measured_on_the_server(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse).json()
    q = started["questions"][0]
    clock.advance(20 + 1.5 + 0.1)
    res = answer(client, ayse, started["attempt_id"], q["id"], correct_of(content, q["id"])).json()
    assert res["correct"] is False
    assert res["points"] == 0


def test_choice_minus_one_means_time_ran_out(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse).json()
    q = started["questions"][0]
    res = answer(client, ayse, started["attempt_id"], q["id"], -1).json()
    assert res["correct"] is False and res["points"] == 0


@pytest.mark.parametrize("choice", [4, -2])
def test_choice_must_be_in_range(client: TestClient, content: Session, ayse, clock, choice: int) -> None:
    started = start(client, ayse).json()
    q = started["questions"][0]
    assert answer(client, ayse, started["attempt_id"], q["id"], choice).status_code == 422


def test_score_cannot_come_from_the_browser(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse).json()
    q = started["questions"][0]
    res = client.post(
        f"{QUIZ}/attempts/{started['attempt_id']}/answers",
        json={"question_id": q["id"], "choice": -1, "points": 10_000, "score": 10_000},
        headers=ayse.auth,
    ).json()
    assert res["score"] == 0


def test_another_member_cannot_use_my_attempt(client: TestClient, content: Session, ayse, member_factory, clock) -> None:
    mert = member_factory("mert")
    started = start(client, ayse).json()
    q = started["questions"][0]
    res = answer(client, mert, started["attempt_id"], q["id"], 0)
    assert res.status_code == 404
    assert nxt(client, mert, started["attempt_id"]).status_code == 404


def test_finished_round_is_closed_and_xp_is_given_once(
    client: TestClient, content: Session, ayse, clock
) -> None:
    started = start(client, ayse).json()
    attempt = started["attempt_id"]
    for i, q in enumerate(started["questions"]):
        if i:
            nxt(client, ayse, attempt)
        last = answer(client, ayse, attempt, q["id"], correct_of(content, q["id"]))
    assert last.json()["summary"]["xp_gained"] == 20
    q = started["questions"][-1]
    res = answer(client, ayse, attempt, q["id"], 0)
    assert res.status_code == 409 and res.json()["error"]["code"] == "attempt_finished"
    assert nxt(client, ayse, attempt).json() == {"ok": False}
    # Aynı kitap ikinci kez kaydedilmez. (Eskiden burada turun kimliği kullanılıyordu; K2
    # kararından beri XP hakkı kitap başınadır, kayıt anahtarı kitabın kimliğidir.)
    service = client.app.state.gamification_service
    book_id = client.get("/api/v1/books/by-slug/1984").json()["id"]
    assert service.record_quiz(ayse.user_id, book_id, 4, 4).recorded is False


# K2: her üye her kitabın quiz'inden yalnızca ilk bitirdiği turda XP alır.


def test_replaying_the_same_book_gives_xp_only_once(client: TestClient, content: Session, ayse, clock) -> None:
    first = play_perfect(client, content, ayse)
    assert first["xp_gained"] == 20 and first["xp_already_awarded"] is False
    for _ in range(2):
        again = play_perfect(client, content, ayse)
        # Tur normal oynanır ve puanı gösterilir, ama XP verilmez.
        assert again["correct_count"] == 4 and again["score"] > 0
        assert again["xp_gained"] == 0 and again["xp_already_awarded"] is True
        assert again["total_xp"] == 20
        assert again["new_badges"] == []
    assert total_xp(client, ayse) == 20  # 20 + 0 + 0, eskiden 60'tı


def test_duel_then_single_share_one_xp_award(client: TestClient, content: Session, ayse, clock) -> None:
    duel = play_perfect(client, content, ayse, mode="duello")
    assert duel["xp_gained"] == 20 and duel["xp_already_awarded"] is False
    single = play_perfect(client, content, ayse, mode="tek")
    assert single["xp_gained"] == 0 and single["xp_already_awarded"] is True
    assert total_xp(client, ayse) == 20


def test_different_books_each_give_xp(client: TestClient, content: Session, ayse, clock) -> None:
    assert play_perfect(client, content, ayse, "1984")["xp_gained"] == 20
    other = play_perfect(client, content, ayse, "hayvan-ciftligi")
    assert other["xp_gained"] == 20 and other["xp_already_awarded"] is False
    assert total_xp(client, ayse) == 40


def test_two_members_on_the_same_book_both_get_xp(
    client: TestClient, content: Session, ayse, member_factory, clock
) -> None:
    mert = member_factory("mert")
    assert play_perfect(client, content, ayse)["xp_gained"] == 20
    theirs = play_perfect(client, content, mert)
    assert theirs["xp_gained"] == 20 and theirs["xp_already_awarded"] is False
    assert total_xp(client, ayse) == 20 and total_xp(client, mert) == 20


def test_duel_mode_is_recorded_like_single(client: TestClient, content: Session, ayse, clock) -> None:
    started = start(client, ayse, mode="duello")
    assert started.status_code == 201
    assert started.json()["mode"] == "duello"
    assert start(client, ayse, mode="takim").status_code == 422


def test_level_badge_appears_in_the_summary(
    client: TestClient, content: Session, ayse, clock, engine: Engine
) -> None:
    uid = uuid.UUID(ayse.user_id)
    with engine.begin() as conn:
        key = uid if engine.dialect.name == "postgresql" else uid.hex
        conn.execute(text("INSERT INTO user_gamification (user_id, total_xp) VALUES (:u, 1590)"), {"u": key})
    started = start(client, ayse).json()
    attempt = started["attempt_id"]
    for i, q in enumerate(started["questions"]):
        if i:
            nxt(client, ayse, attempt)
        res = answer(client, ayse, attempt, q["id"], correct_of(content, q["id"])).json()
    summary = res["summary"]
    assert summary["total_xp"] == 1610 and summary["level"] == 5 and summary["leveled_up"] is True
    assert [b["code"] for b in summary["new_badges"]] == ["rising_star"]


def test_concurrent_answers_count_once(client: TestClient, content: Session, ayse, clock, engine: Engine) -> None:
    if engine.dialect.name == "sqlite":
        pytest.skip("SQLite yazmaları sıraya alır; yarış PostgreSQL'de anlamlı")
    started = start(client, ayse).json()
    q = started["questions"][0]
    right = correct_of(content, q["id"])
    with ThreadPoolExecutor(4) as pool:
        codes = list(pool.map(lambda _: answer(client, ayse, started["attempt_id"], q["id"], right).status_code, range(4)))
    assert sorted(codes) == [200, 409, 409, 409]


def test_stale_unfinished_attempts_are_purged(client: TestClient, content: Session, ayse, clock, engine) -> None:
    first = start(client, ayse).json()["attempt_id"]
    clock.advance(3 * 3600)
    start(client, ayse)
    with engine.connect() as conn:
        ids = {str(r[0]) for r in conn.execute(text("SELECT id FROM quiz_attempts"))}
    normalized = {i.replace("-", "") for i in ids}
    assert first.replace("-", "") not in normalized
    assert len(ids) == 1


def test_start_rate_limit(client: TestClient, content: Session, ayse) -> None:
    from app.core.rate_limit import SlidingWindowLimiter

    client.app.state.quiz_start_limiter = SlidingWindowLimiter(2, 600)
    assert start(client, ayse).status_code == 201
    assert start(client, ayse).status_code == 201
    res = start(client, ayse)
    assert res.status_code == 429
    assert "Retry-After" in res.headers


def test_score_answer_unit() -> None:
    asked = datetime(2026, 1, 1, tzinfo=timezone.utc)
    assert quiz_svc.score_answer(asked, asked + timedelta(seconds=1), 2, 2) == (True, 140, True)
    assert quiz_svc.score_answer(asked, asked + timedelta(seconds=7), 2, 2) == (True, 100 + 15 * 2, False)
    assert quiz_svc.score_answer(asked, asked + timedelta(seconds=21.5), 2, 2) == (True, 100, False)
    assert quiz_svc.score_answer(asked, asked + timedelta(seconds=21.6), 2, 2) == (False, 0, False)
    assert quiz_svc.score_answer(asked.replace(tzinfo=None), asked + timedelta(seconds=1), 1, 2) == (False, 0, False)
