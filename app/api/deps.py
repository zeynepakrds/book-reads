"""FastAPI bağımlılıkları: veritabanı oturumu, Google istemcisi, yönetici yetkisi."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.books.google_books import GoogleBooksClient
from app.services.books import CatalogError

_bearer = HTTPBearer(auto_error=False, description="Yönetici servis anahtarı (BOOKS_ADMIN_TOKEN)")


def get_session(request: Request) -> Iterator[Session]:
    session = request.app.state.session_factory()
    try:
        yield session
    finally:
        session.close()


def get_google(request: Request) -> GoogleBooksClient | None:
    return request.app.state.google


def require_admin(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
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
