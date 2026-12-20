"""FastAPI bağımlılıkları: veritabanı oturumu, Google istemcisi, üye ve yönetici yetkisi."""

from __future__ import annotations

import hmac
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.books.google_books import GoogleBooksClient
from app.core.rate_limit import client_ip
from app.db.users import User, UserSession
from app.services import auth as auth_svc
from app.services.books import CatalogError

bearer = HTTPBearer(
    auto_error=False,
    description="Oturum anahtarı (üye/yönetici) ya da yönetici servis anahtarı (BOOKS_ADMIN_TOKEN)",
)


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


BearerDep = Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]


def _bearer_token(credentials: HTTPAuthorizationCredentials | None) -> str | None:
    if credentials is None or credentials.scheme.lower() != "bearer":
        return None
    return credentials.credentials


def current_member(
    session: Annotated[Session, Depends(get_session)], credentials: BearerDep
) -> tuple[User, UserSession]:
    """Üye oturumu zorunlu. Yönetici oturumu üye yetkisi vermez (web ile aynı)."""
    found = auth_svc.resolve(session, _bearer_token(credentials), kind="member")
    if found is None:
        raise CatalogError(401, "unauthorized", "Bu işlem için giriş yapmalısın.")
    return found


def optional_member(
    session: Annotated[Session, Depends(get_session)], credentials: BearerDep
) -> tuple[User, UserSession] | None:
    """Üye oturumu varsa döner; yoksa (ya da geçersizse) ``None``. Herkese açık uçlar için."""
    return auth_svc.resolve(session, _bearer_token(credentials), kind="member")


def current_admin_session(
    session: Annotated[Session, Depends(get_session)], credentials: BearerDep
) -> tuple[User, UserSession]:
    found = auth_svc.resolve(session, _bearer_token(credentials), kind="admin")
    if found is None:
        raise CatalogError(401, "unauthorized", "Yönetici oturumu gerekli.")
    return found


def require_admin(
    request: Request,
    session: Annotated[Session, Depends(get_session)],
    credentials: BearerDep,
) -> User | None:
    """Yönetici yetkisi: yönetici oturumu (``POST /api/v1/admin/login``) ya da
    sunucular arası işler için ``BOOKS_ADMIN_TOKEN`` servis anahtarı.

    Servis anahtarıyla gelinirse ``None``, oturumla gelinirse yönetici döner.
    """
    token = _bearer_token(credentials)
    if token is None:
        raise CatalogError(401, "unauthorized", "Yönetici yetkisi gerekli.")
    if _is_admin(request, credentials):
        return None
    found = auth_svc.resolve(session, token, kind="admin")
    if found is None:
        raise CatalogError(403, "forbidden", "Yönetici yetkisi geçersiz ya da süresi dolmuş.")
    return found[0]
