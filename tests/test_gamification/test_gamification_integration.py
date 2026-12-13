"""
Hafta 5 — Entegrasyon testleri: POST /api/v1/reading-logs

İstek → doğrulama → servis → depo → yanıt zincirini uçtan uca çalıştırır. Aynı senaryolar
bellek içi depoda ve (SQL katmanı eklendiğinde) gerçek bir SQL veritabanında çalışır.
"""
import json
from datetime import date, timedelta

import pytest

from app.api.v1.reading_logs import REPLAY_HEADER, handle_create_reading_log
from app.core.gamification.streak_engine import StreakState, process_day
from app.core.gamification.xp_engine import calculate_reading_xp
from support import BOOK_1, BOOK_2, USER_1, MemoryEnv, key, new_uuid

try:
    from support_sql import SqlEnv
except ImportError:   # SQL katmanı henüz repoya eklenmedi
    SqlEnv = None

ROADMAP_FIELDS = {"earned_xp", "new_streak", "is_streak_extended", "leveled_up",
                  "current_level", "xp_to_next_level"}


class IntegrationScenarios:
    env_factory = None

    def make_env(self):
        return self.env_factory()

    @staticmethod
    def post(env, payload, *, idempotency_key="auto", user=USER_1):
        if idempotency_key == "auto":
            idempotency_key = env.next_key()
        return handle_create_reading_log(
            env.service, user_id=user, idempotency_key=idempotency_key, payload=payload)

    # ─── başarılı istek ───────────────────────────────────────────
    def test_success_returns_roadmap_fields_and_details(self):
        with self.make_env() as env:
            env.seed_user(total_xp=1397, current_streak=7, longest_streak=14,
                          streak_settled_through=date(2026, 11, 19))
            env.seed_book(BOOK_1, 500)
            response = self.post(env, {"book_id": BOOK_1, "pages_read": 35})
            body = response.body
            assert response.status_code == 200 and response.headers == {}
            assert ROADMAP_FIELDS <= set(body) and {"xp_summary", "gamification_state", "book"} <= set(body)
            assert (body["earned_xp"], body["new_streak"], body["current_level"]) == (53, 8, 4)
            assert body["xp_to_next_level"] == 150 and body["leveled_up"] is False
            assert json.loads(json.dumps(body)) == body                 # JSON olarak serileştirilebilir

    def test_replay_is_marked_with_a_header_and_adds_nothing(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            first = self.post(env, {"book_id": BOOK_1, "pages_read": 20}, idempotency_key=key(3))
            again = self.post(env, {"book_id": BOOK_1, "pages_read": 20}, idempotency_key=key(3))
            assert first.status_code == again.status_code == 200
            assert again.body == first.body
            assert first.headers == {} and again.headers == {REPLAY_HEADER: "true"}
            assert env.user_state().total_xp == 35 and env.event_count() == 1

    def test_user_profile_columns_are_updated_atomically_with_the_event(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 35)
            before = env.snapshot()
            failing = env.failing_service("insert_event")
            with pytest.raises(RuntimeError):                          # beklenmeyen hata yutulmaz (çerçeve 500 döner)
                handle_create_reading_log(
                    failing, user_id=USER_1, idempotency_key=key(1), payload={"book_id": BOOK_1, "pages_read": 35})
            assert env.snapshot() == before                            # XP, streak ve seviye değişmedi
            assert self.post(env, {"book_id": BOOK_1, "pages_read": 35}).status_code == 200

    # ─── istek doğrulaması ────────────────────────────────────────
    def test_idempotency_key_header_is_required_and_must_be_a_uuid(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            payload = {"book_id": BOOK_1, "pages_read": 10}
            for missing in (None, "", "   "):
                response = self.post(env, payload, idempotency_key=missing)
                assert response.status_code == 400
                assert set(response.body) == {"error"}
                assert response.body["error"]["code"] == "idempotency_key_required"
                assert response.body["error"]["details"][0]["loc"] == ["header", "Idempotency-Key"]
            invalid = self.post(env, payload, idempotency_key="not-a-uuid")
            assert invalid.status_code == 400 and invalid.body["error"]["code"] == "idempotency_key_invalid"
            assert invalid.body["error"]["details"][0]["loc"] == ["header", "Idempotency-Key"]
            assert env.event_count() == 0

    def test_body_must_be_an_object_with_exactly_book_id_and_pages_read(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book()
            bad_payloads = [
                None, [], "text", 5,
                {}, {"book_id": BOOK_1}, {"pages_read": 10},
                {"book_id": BOOK_1, "pages_read": 10, "daily_target": 1},
                {"book_id": BOOK_1, "pages_read": 10, "client_local_time": "2026-11-20T01:00:00"},
                {"book_id": BOOK_1, "pages_read": 10, "user_id": new_uuid()},
                {"book_id": BOOK_1, "pages_read": "10"}, {"book_id": BOOK_1, "pages_read": 0},
                {"book_id": BOOK_1, "pages_read": 1001}, {"book_id": BOOK_1, "pages_read": True},
                {"book_id": "not-a-uuid", "pages_read": 10},
            ]
            for payload in bad_payloads:
                response = self.post(env, payload)
                assert response.status_code == 422, payload
                assert set(response.body) == {"error"}
                assert response.body["error"]["code"] == "validation_error"
                if isinstance(payload, dict):
                    detail = response.body["error"]["details"][0]
                    assert detail["loc"][0] == "body" and detail["type"] == "validation_error"
                else:
                    assert "details" not in response.body["error"]
            assert env.event_count() == 0

    # ─── hata eşleme ──────────────────────────────────────────────
    def test_service_errors_map_to_http_statuses(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 50)
            env.seed_book(BOOK_2, 30)
            cases = []
            cases.append((self.post(env, {"book_id": new_uuid(), "pages_read": 5}), 404, "book_not_found"))
            cases.append((self.post(env, {"book_id": BOOK_1, "pages_read": 5}, user=new_uuid()), 404, "user_not_found"))
            cases.append((self.post(env, {"book_id": BOOK_1, "pages_read": 51}), 422, "pages_exceed_book_length"))
            self.post(env, {"book_id": BOOK_1, "pages_read": 10}, idempotency_key=key(50))
            cases.append((self.post(env, {"book_id": BOOK_1, "pages_read": 11}, idempotency_key=key(50)),
                          409, "idempotency_key_reused"))
            self.post(env, {"book_id": BOOK_2, "pages_read": 30})
            cases.append((self.post(env, {"book_id": BOOK_2, "pages_read": 1}), 409, "book_already_completed"))
            for response, status, code in cases:
                assert (response.status_code, response.body["error"]["code"]) == (status, code), code
                assert set(response.body) == {"error"}
                detail = response.body["error"]["details"][0]
                assert set(detail) == {"loc", "msg", "type"} and detail["type"] == code

    # ─── çok günlü senaryo: servis == çekirdek motor ──────────────
    def test_multi_day_scenario_matches_an_independent_reference_model(self):
        """14 gün: boş günler, 10 sayfa altı günler, freeze, sıfırlanma ve 7 günlük çarpan kademesi."""
        daily_pages = [12, 25, 5, 30, 0, 0, 18, 40, 22, 15, 0, 60, 33, 20]
        start = date(2026, 11, 16)                                    # Pazartesi
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 5000)
            reference, total_xp, earned_by_service = StreakState(), 0, 0
            for offset, pages in enumerate(daily_pages):
                day = start + timedelta(days=offset)
                if pages:
                    env.clock.set(f"{day.isoformat()}T12:00:00+00:00")
                    response = self.post(env, {"book_id": BOOK_1, "pages_read": pages})
                    assert response.status_code == 200
                    expected = calculate_reading_xp(pages, 20, 0, reference.current_streak)["reading_total_xp"]
                    assert response.body["earned_xp"] == expected, f"gün {offset + 1}"
                    total_xp += expected
                    earned_by_service += response.body["earned_xp"]
                reference = process_day(reference, day, pages >= 10).state
            saved = env.user_state()
            assert saved.total_xp == total_xp == earned_by_service
            assert (saved.current_streak, saved.longest_streak) == (reference.current_streak, reference.longest_streak)
            assert saved.freeze_credits == reference.freeze_credits

    def test_total_xp_equals_the_sum_of_all_earned_xp(self):
        with self.make_env() as env:
            env.seed_user()
            env.seed_book(BOOK_1, 5000)
            earned = 0
            for offset, pages in enumerate([40, 120, 7, 260, 15, 15]):
                env.clock.set(f"2026-11-{16 + offset:02d}T12:00:00+00:00")
                earned += self.post(env, {"book_id": BOOK_1, "pages_read": pages}).body["earned_xp"]
            assert env.user_state().total_xp == earned

    def test_level_up_is_visible_in_the_response(self):
        with self.make_env() as env:
            env.seed_user(total_xp=8090)
            env.seed_book()
            body = self.post(env, {"book_id": BOOK_1, "pages_read": 10}).body
            assert body["leveled_up"] is True and body["current_level"] == 10
            assert body["gamification_state"]["levels_gained"] == 1


class TestIntegrationOnMemory(IntegrationScenarios):
    env_factory = MemoryEnv


if SqlEnv is not None:
    class TestIntegrationOnSql(IntegrationScenarios):
        env_factory = SqlEnv
