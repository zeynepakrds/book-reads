"""
Hafta 5 — FastAPI sarmalayıcısı testleri (`app/api/v1/router.py`)

HTTP davranışının asıl mantığı `reading_logs.py` denetleyicisinde ve entegrasyon testlerinde
doğrulanır; burada yalnızca FastAPI bağlantısı (yol, başlık, gövde, bağımlılıklar) denetlenir.
FastAPI ve httpx kurulu değilse bu dosya atlanır.
"""
import pytest

from app.api.v1.router import create_router
from support import BOOK_1, USER_1, MemoryEnv, key

try:
    from fastapi import FastAPI, Header
    from fastapi.testclient import TestClient
except ImportError:
    pytest.skip("fastapi ve httpx kurulu değil", allow_module_level=True)

URL = "/api/v1/reading-logs"


def build_client(env):
    app = FastAPI()

    def get_service():
        return env.service

    def get_user(x_test_user: str = Header(...)):
        return x_test_user          # gerçek uygulamada oturumdaki kullanıcı (JWT) çözülür

    app.include_router(create_router(get_service, get_user))
    return TestClient(app)


def headers(idempotency_key=None, user=USER_1):
    result = {"X-Test-User": user}
    if idempotency_key:
        result["Idempotency-Key"] = idempotency_key
    return result


class TestRouter:
    def make(self):
        env = MemoryEnv()
        env.seed_user()
        env.seed_book()
        return env, build_client(env)

    def test_success_returns_the_service_body(self):
        env, client = self.make()
        response = client.post(URL, json={"book_id": BOOK_1, "pages_read": 35}, headers=headers(key(1)))
        assert response.status_code == 200
        body = response.json()
        assert body["earned_xp"] == 50 and body["new_streak"] == 1
        assert env.user_state().total_xp == 50

    def test_replay_returns_the_same_body_with_a_marker_header(self):
        _, client = self.make()
        first = client.post(URL, json={"book_id": BOOK_1, "pages_read": 20}, headers=headers(key(2)))
        again = client.post(URL, json={"book_id": BOOK_1, "pages_read": 20}, headers=headers(key(2)))
        assert again.json() == first.json()
        assert "idempotent-replayed" not in first.headers
        assert again.headers["Idempotent-Replayed"] == "true"

    def test_missing_idempotency_key_is_a_400(self):
        _, client = self.make()
        response = client.post(URL, json={"book_id": BOOK_1, "pages_read": 10}, headers=headers())
        assert response.status_code == 400
        body = response.json()
        assert set(body) == {"error"} and body["error"]["code"] == "idempotency_key_required"
        assert body["error"]["details"][0]["loc"] == ["header", "Idempotency-Key"]

    def test_invalid_fields_are_a_422_with_our_error_shape(self):
        _, client = self.make()
        response = client.post(URL, json={"book_id": BOOK_1, "pages_read": "10"}, headers=headers(key(3)))
        assert response.status_code == 422
        body = response.json()
        assert set(body) == {"error"} and body["error"]["code"] == "validation_error"
        assert body["error"]["details"][0]["loc"] == ["body", "pages_read"]

    def test_service_errors_are_mapped(self):
        _, client = self.make()
        unknown_book = "c5b9f432-83fd-4dc4-a22c-ab9d2fac4f21"
        response = client.post(URL, json={"book_id": unknown_book, "pages_read": 10}, headers=headers(key(4)))
        assert response.status_code == 404
        body = response.json()
        assert set(body) == {"error"} and body["error"]["code"] == "book_not_found"
        assert body["error"]["details"][0]["loc"] == ["body", "book_id"]

    def test_a_body_that_is_not_an_object_is_rejected(self):
        _, client = self.make()
        response = client.post(URL, json=[1, 2, 3], headers=headers(key(5)))
        assert response.status_code == 422

    def test_authentication_dependency_is_required(self):
        _, client = self.make()
        response = client.post(URL, json={"book_id": BOOK_1, "pages_read": 10}, headers={"Idempotency-Key": key(6)})
        assert response.status_code == 422        # örnek bağımlılık başlığı zorunlu kılıyor

    def test_route_is_documented_in_openapi(self):
        _, client = self.make()
        schema = client.get("/openapi.json").json()
        assert "post" in schema["paths"][URL]
