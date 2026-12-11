"""FastAPI bağımlılıkları: veritabanı oturumu, Google istemcisi, yönetici yetkisi."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.books.google_books import GoogleBooksClient
from app.core.rate_limit import client_ip
from app.services.books import CatalogError

bearer = HTTPBearer(auto_error=False, description="Yönetici servis anahtarı (BOOKS_ADMIN_TOKEN)")


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_google(request: Request) -> GoogleBooksClient | None:
    return request.app.state.google


def _is_admin(request: Request, credentials: HTTPAuthorizationCredentials | None) -> bool:
    expected: str | None = request.app.state.settings.admin_token
    return bool(
        expected
        and credentials is not None
        and credentials.scheme.lower() == "bearer"
        and hmac.compare_digest(credentials.credentials.encode(), expected.encode())
    )


def request_ip(request: Request) -> str:
    peer = request.client.host if request.client else None
    return client_ip(
        peer, request.headers.get("x-forwarded-for"), request.app.state.trusted_networks
    )


def google_search_gate(
    request: Request, credentials: HTTPAuthorizationCredentials | None
) -> tuple[bool, int]:
    """Google araması bu istek için serbest mi? ``(izin, bekleme_saniyesi)``.

    Sınır yalnızca Google'a gidecek aramalarda sayılır (çağıran karar verir).
    Yönetici anahtarı taşıyan istekler sınırlanmaz.
    """
    if _is_admin(request, credentials):
        return True, 0
    per_ip = request.app.state.google_ip_limiter
    overall = request.app.state.google_global_limiter
    key = request_ip(request)
    if not per_ip.hit(key):
        return False, per_ip.retry_after(key)
    if not overall.hit("*"):
        return False, overall.retry_after("*")
    return True, 0


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> None:
    """Geçici yönetici doğrulaması: ``Authorization: Bearer <BOOKS_ADMIN_TOKEN>``.

    Kalıcı yöntem (ortak oturum / JWT) docs/06 Açık Konu 1'de karara bağlanınca
    yalnızca bu fonksiyon değişecek.
    """
    expected: str | None = request.app.state.settings.admin_token
    if not expected:
        raise CatalogError(403, "forbidden", "Yönetici işlemleri bu sunucuda kapalı.")
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise CatalogError(401, "unauthorized", "Yönetici anahtarı gerekli.")
    if not hmac.compare_digest(credentials.credentials.encode(), expected.encode()):
        raise CatalogError(403, "forbidden", "Yönetici anahtarı geçersiz.")


BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
