"""Testlerde ortak yardımcılar: örnek yanıt yükleme ve sahte Google sunucusu."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

import httpx

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def load_fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeGoogle:
    """``httpx.MockTransport`` için yönlendirici; gelen istekleri kaydeder."""

    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.routes: dict[str, Callable[[httpx.Request], httpx.Response]] = {}
        self.default: Callable[[httpx.Request], httpx.Response] = lambda r: httpx.Response(
            200, json={"kind": "books#volumes", "totalItems": 0}
        )

    def on(self, path: str, status: int = 200, json_body: dict | None = None, fixture: str | None = None):
        body = load_fixture(fixture) if fixture else (json_body or {})
        self.routes[path] = lambda r: httpx.Response(status, json=body)
        return self

    def on_call(self, path: str, handler: Callable[[httpx.Request], httpx.Response]):
        self.routes[path] = handler
        return self

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        handler = self.routes.get(request.url.path, self.default)
        return handler(request)
