"""Üyelik uçları: ``/api/v1/auth``, ``/api/v1/users/me``, ``/api/v1/admin`` (docs/10).

Anahtar JSON gövdesinde döner; çerezi Next.js sunucusu kendi alan adında kurar
(HttpOnly, üye için SameSite=Lax, yönetici için Strict) ve sonraki isteklerde
``Authorization: Bearer <anahtar>`` olarak iletir.
"""

from __future__ import annotations

import asyncio
import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.api.auth_schemas import (
    AuthResponse,
    LoginRequest,
    PasswordChange,
    ProfileUpdate,
    RegisterRequest,
    RevokeResult,
    SessionInfo,
    SessionList,
    SessionOut,
    UserOut,
)
from app.api.deps import current_admin_session, current_member, get_session, request_ip
from app.api.schemas import ErrorResponse
from app.core.auth import rules
from app.core.books.text import clean_text
from app.core.rate_limit import SlidingWindowLimiter
from app.db.users import User, UserSession
from app.services import auth as svc
from app.services.books import CatalogError

SessionDep = Annotated[Session, Depends(get_session)]
MemberDep = Annotated[tuple[User, UserSession], Depends(current_member)]
AdminSessionDep = Annotated[tuple[User, UserSession], Depends(current_admin_session)]

_ERRORS = {
    401: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}

auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"], responses=_ERRORS)
users_router = APIRouter(prefix="/api/v1/users", tags=["auth"], responses=_ERRORS)
admin_router = APIRouter(prefix="/api/v1/admin", tags=["auth"], responses=_ERRORS)


#: Başarısız girişteki bekleme süresine eklenen rastgelelik. Tahmin edilemesin diye
#: işletim sisteminin güvenli rastgele kaynağı kullanılır.
_JITTER = secrets.SystemRandom()


# --------------------------------------------------------------------------- yardımcılar


class LoginLimiters:
    """Giriş/kayıt deneme sınırları (web'deki ``rate-limit.ts`` ile aynı değerler).

    Girişte yalnızca BAŞARISIZ denemeler sayılır; başarılı giriş IP ve kimlik
    sayaçlarını sıfırlar.
    """

    def __init__(self) -> None:
        w = rules.LOGIN_WINDOW
        self.ip = SlidingWindowLimiter(rules.LOGIN_PER_IP, w)
        self.identifier = SlidingWindowLimiter(rules.LOGIN_PER_IDENTIFIER, w)
        self.total = SlidingWindowLimiter(rules.LOGIN_TOTAL, w)
        self.register_ip = SlidingWindowLimiter(rules.REGISTER_PER_IP, rules.REGISTER_WINDOW)


def _limiters(request: Request) -> LoginLimiters:
    return request.app.state.login_limiters


def _too_many(wait: int, message: str) -> CatalogError:
    return CatalogError(
        429, "too_many_attempts", message, headers={"Retry-After": str(max(1, wait))}
    )


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        username=user.username,
        email=user.email,
        display_name=user.display_name,
        avatar_color=user.avatar_color,
        avatar_icon=user.avatar_icon,
        role=user.role,  # type: ignore[arg-type]
        created_at=svc.aware(user.created_at),
        last_login_at=svc.aware(user.last_login_at) if user.last_login_at else None,
    )


def _auth_response(user: User, issued: svc.IssuedSession, persistent: bool) -> AuthResponse:
    return AuthResponse(
        user=_user_out(user),
        session=SessionOut(
            token=issued.token,
            kind=issued.row.kind,  # type: ignore[arg-type]
            expires_at=svc.aware(issued.row.expires_at),
            persistent=persistent,
        ),
    )


async def _login(
    request: Request, session: Session, body: LoginRequest, *, kind: svc.Kind
) -> AuthResponse:
    lim = _limiters(request)
    ident = clean_text(body.identifier).lower()[:254]
    prefix = "admin:" if kind == "admin" else ""
    keys = (
        (lim.ip, f"{prefix}{request_ip(request)}"),
        (lim.identifier, f"{prefix}{ident}"),
        (lim.total, f"{prefix}*"),
    )
    for limiter, key in keys:
        if limiter.blocked(key):
            wait = limiter.retry_after(key)
            raise _too_many(
                wait, f"Çok fazla hatalı deneme. {-(-wait // 60)} dakika sonra tekrar dene."
            )
    if not ident or not body.password:
        raise svc.field_error(
            422,
            "validation_error",
            "Kullanıcı adını ve şifreni yazmalısın.",
            {
                **({"identifier": "Boş olamaz."} if not ident else {}),
                **({"password": "Boş olamaz."} if not body.password else {}),
            },
        )

    user = svc.authenticate(session, ident, body.password)
    if user is not None and kind == "admin" and user.role != "admin":
        user = None
    if user is None:
        for limiter, key in keys:
            limiter.record(key)
        delay = request.app.state.login_failure_delay
        if delay:
            await asyncio.sleep(delay + _JITTER.random() * 0.3)
        # Hangisinin yanlış olduğu bilerek söylenmez (hesap var mı anlaşılmasın).
        raise CatalogError(401, "invalid_credentials", "Kullanıcı adı ya da şifre hatalı.")

    lim.ip.reset(keys[0][1])
    lim.identifier.reset(keys[1][1])
    remember = body.remember and kind == "member"
    issued = svc.create_session(
        session,
        user,
        kind=kind,
        remember=remember,
        user_agent=request.headers.get("user-agent"),
        ip=request_ip(request),
    )
    return _auth_response(user, issued, persistent=remember)


# --------------------------------------------------------------------------- üye


@auth_router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Kayıt ol (oturum da açılır)",
)
def register(request: Request, session: SessionDep, body: RegisterRequest) -> AuthResponse:
    lim = _limiters(request).register_ip
    key = request_ip(request)
    if not lim.hit(key):
        raise _too_many(
            lim.retry_after(key), "Bu bağlantıdan çok fazla kayıt denendi. Biraz sonra tekrar dene."
        )
    if not body.accept_terms:
        raise svc.field_error(
            422,
            "validation_error",
            "Birkaç şeyi düzeltmemiz lazım.",
            {"accept_terms": "Devam etmek için kuralları kabul etmelisin."},
        )
    user = svc.register(session, username=body.username, email=body.email, password=body.password)
    issued = svc.create_session(
        session,
        user,
        kind="member",
        remember=True,
        user_agent=request.headers.get("user-agent"),
        ip=key,
    )
    return _auth_response(user, issued, persistent=True)


@auth_router.post("/login", response_model=AuthResponse, summary="Giriş yap")
async def login(request: Request, session: SessionDep, body: LoginRequest) -> AuthResponse:
    return await _login(request, session, body, kind="member")


@auth_router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Bu oturumu kapat"
)
def logout(session: SessionDep, member: MemberDep) -> Response:
    svc.logout(session, member[1])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@auth_router.get("/me", response_model=UserOut, summary="Oturumdaki üye")
def me(member: MemberDep) -> UserOut:
    return _user_out(member[0])


@auth_router.get("/sessions", response_model=SessionList, summary="Açık oturumlarım")
def sessions(session: SessionDep, member: MemberDep) -> SessionList:
    user, current = member
    rows = svc.list_sessions(session, user)
    return SessionList(
        sessions=[
            SessionInfo(
                id=r.token_hash[:12],
                kind=r.kind,  # type: ignore[arg-type]
                current=r.token_hash == current.token_hash,
                created_at=svc.aware(r.created_at),
                last_seen_at=svc.aware(r.last_seen_at),
                expires_at=svc.aware(r.expires_at),
                user_agent=r.user_agent,
                ip=str(r.ip) if r.ip else None,
            )
            for r in rows
        ]
    )


@auth_router.delete(
    "/sessions", response_model=RevokeResult, summary="Bu oturum dışındaki oturumları kapat"
)
def revoke_others(session: SessionDep, member: MemberDep) -> RevokeResult:
    return RevokeResult(revoked=svc.revoke_other_sessions(session, *member))


@users_router.patch("/me", response_model=UserOut, summary="Profilimi güncelle")
def update_me(session: SessionDep, member: MemberDep, body: ProfileUpdate) -> UserOut:
    user = svc.update_profile(
        session,
        member[0],
        display_name=body.display_name,
        avatar_color=body.avatar_color,
        avatar_icon=body.avatar_icon,
    )
    return _user_out(user)


@users_router.post(
    "/me/password",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Şifremi değiştir (diğer oturumlar kapanır)",
)
def change_password(session: SessionDep, member: MemberDep, body: PasswordChange) -> Response:
    user, current = member
    svc.change_password(
        session, user, current, current=body.current_password, new=body.new_password
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- yönetici


@admin_router.post(
    "/login",
    response_model=AuthResponse,
    summary="Yönetici girişi (role = admin; 8 saat, 45 dk hareketsizlikte kapanır)",
)
async def admin_login(request: Request, session: SessionDep, body: LoginRequest) -> AuthResponse:
    return await _login(request, session, body, kind="admin")


@admin_router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Yönetici oturumunu kapat"
)
def admin_logout(session: SessionDep, admin: AdminSessionDep) -> Response:
    svc.logout(session, admin[1])
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@admin_router.get("/me", response_model=UserOut, summary="Oturumdaki yönetici")
def admin_me(admin: AdminSessionDep) -> UserOut:
    return _user_out(admin[0])
