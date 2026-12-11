"""Üyelik iş mantığı: kayıt, giriş, oturum, profil (docs/09, Seçenek B).

Oturum modeli web ile aynıdır: istemciye 256 bit rastgele anahtar verilir,
veritabanında yalnızca SHA-256 özeti tutulur. Üye ve yönetici oturumları ayrıdır:
bir üye oturumu yönetici yetkisi vermez.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import rules
from app.core.auth.passwords import hash_password, password_problem, verify_password
from app.core.auth.tokens import TOKEN_RE, new_token, token_hash
from app.core.books.text import clean_text
from app.db.users import User, UserSession
from app.services.books import CatalogError

Kind = Literal["member", "admin"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def aware(dt: datetime) -> datetime:
    """SQLite saat dilimini saklamaz; okunan değerler UTC kabul edilir."""
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def field_error(status: int, code: str, message: str, fields: dict[str, str]) -> CatalogError:
    return CatalogError(
        status,
        code,
        message,
        details=[{"loc": ["body", k], "msg": v, "type": code} for k, v in fields.items()],
    )


# --------------------------------------------------------------------------- kayıt


def register(session: Session, *, username: str, email: str, password: str) -> User:
    username = clean_text(username).lower()
    email = clean_text(email).lower()
    problems: dict[str, str] = {}
    if p := rules.username_problem(username):
        problems["username"] = p
    if p := rules.email_problem(email):
        problems["email"] = p
    if p := password_problem(password, username=username, email=email):
        problems["password"] = p
    if problems:
        raise field_error(422, "validation_error", "Birkaç şeyi düzeltmemiz lazım.", problems)

    taken = session.execute(
        select(User.username, User.email).where(or_(User.username == username, User.email == email))
    ).all()
    if any(r.username == username for r in taken):
        raise field_error(409, "username_taken", "Bu kullanıcı adı alınmış.",
                          {"username": "Bu kullanıcı adı alınmış. Başka bir tane dene."})
    if taken:
        raise field_error(409, "email_taken", "Bu e-posta ile zaten bir hesap var.",
                          {"email": "Bu e-posta ile zaten bir hesap var. Giriş yapmayı dene."})

    user = User(
        id=uuid.uuid4(),
        username=username,
        email=email,
        password_hash=hash_password(password),
        display_name=username,
        avatar_color=rules.DEFAULT_COLOR,
        avatar_icon=rules.DEFAULT_ICON,
        role="member",
        is_active=True,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError:  # eşzamanlı kayıt
        session.rollback()
        raise field_error(409, "username_taken", "Bu kullanıcı adı ya da e-posta alınmış.",
                          {"username": "Bu kullanıcı adı ya da e-posta alınmış."}) from None
    session.refresh(user)
    return user


# --------------------------------------------------------------------------- giriş


def authenticate(session: Session, identifier: str, password: str) -> User | None:
    """Kullanıcı adı veya e-posta + şifre. Kullanıcı yoksa da şifre özeti hesaplanır."""
    ident = clean_text(identifier).lower()[:254]
    user = (
        session.scalar(select(User).where(or_(User.username == ident, User.email == ident)))
        if ident
        else None
    )
    ok = verify_password(password, user.password_hash if user else None)
    if not ok or user is None or not user.is_active:
        return None
    return user


@dataclass
class IssuedSession:
    token: str
    row: UserSession


def create_session(
    session: Session,
    user: User,
    *,
    kind: Kind,
    remember: bool = False,
    user_agent: str | None = None,
    ip: str | None = None,
) -> IssuedSession:
    now = utcnow()
    if kind == "admin":
        lifetime, keep = rules.ADMIN_MAX_AGE, rules.ADMIN_MAX_SESSIONS
    else:
        lifetime = rules.MEMBER_REMEMBER if remember else rules.MEMBER_SHORT
        keep = rules.MEMBER_MAX_SESSIONS

    # Süresi dolanları temizle, en fazla `keep` oturum kalsın (en eskiler kapanır).
    session.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )
    existing = session.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id, UserSession.kind == kind)
        .order_by(UserSession.created_at, UserSession.token_hash)
    ).all()
    for old in existing[: max(0, len(existing) - keep + 1)]:
        session.delete(old)

    token = new_token()
    row = UserSession(
        token_hash=token_hash(token),
        user_id=user.id,
        kind=kind,
        created_at=now,
        last_seen_at=now,
        expires_at=now + lifetime,
        user_agent=(user_agent or "")[:300] or None,
        ip=ip if ip and ip != "bilinmiyor" and _is_ip(ip) else None,
    )
    session.add(row)
    user.last_login_at = now
    session.commit()
    return IssuedSession(token=token, row=row)


def _is_ip(value: str) -> bool:
    import ipaddress

    try:
        ipaddress.ip_address(value)
    except ValueError:
        return False
    return True


def resolve(session: Session, token: str | None, *, kind: Kind) -> tuple[User, UserSession] | None:
    """Anahtarın geçerli oturumunu bulur; yoksa/süresi dolduysa ``None``.

    Yönetici oturumlarında 45 dk hareketsizlik sınırı da uygulanır ve kullanıcının
    rolü hâlâ ``admin`` olmalıdır.
    """
    if not token or not TOKEN_RE.match(token):
        return None
    row = session.get(UserSession, token_hash(token))
    if row is None or row.kind != kind:
        return None
    now = utcnow()
    if aware(row.expires_at) <= now or (
        kind == "admin" and now - aware(row.last_seen_at) >= rules.ADMIN_IDLE
    ):
        session.delete(row)
        session.commit()
        return None
    user = row.user
    if not user.is_active or (kind == "admin" and user.role != "admin"):
        return None
    if now - aware(row.last_seen_at) > rules.LAST_SEEN_EVERY:
        row.last_seen_at = now
        session.commit()
    return user, row


def logout(session: Session, row: UserSession) -> None:
    session.delete(row)
    session.commit()


def list_sessions(session: Session, user: User) -> list[UserSession]:
    now = utcnow()
    rows = session.scalars(
        select(UserSession)
        .where(UserSession.user_id == user.id)
        .order_by(UserSession.last_seen_at.desc(), UserSession.token_hash)
    ).all()
    return [r for r in rows if aware(r.expires_at) > now]


def revoke_other_sessions(session: Session, user: User, keep: UserSession) -> int:
    """Bu oturum dışındaki tüm oturumları (üye ve yönetici) kapatır."""
    result = session.execute(
        delete(UserSession).where(
            UserSession.user_id == user.id, UserSession.token_hash != keep.token_hash
        )
    )
    session.commit()
    return result.rowcount or 0


# --------------------------------------------------------------------------- profil


def update_profile(
    session: Session,
    user: User,
    *,
    display_name: str | None = None,
    avatar_color: str | None = None,
    avatar_icon: str | None = None,
) -> User:
    problems: dict[str, str] = {}
    if display_name is not None:
        name = rules.clean_name(display_name)
        if name is None:
            problems["display_name"] = (
                "Görünen ad 2-24 karakter olmalı; harf, rakam, boşluk ve . _ - kullanılabilir."
            )
        else:
            user.display_name = name
    if avatar_color is not None:
        if avatar_color not in rules.AVATAR_COLORS:
            problems["avatar_color"] = "Geçersiz renk."
        else:
            user.avatar_color = avatar_color
    if avatar_icon is not None:
        if avatar_icon not in rules.AVATAR_ICONS:
            problems["avatar_icon"] = "Geçersiz simge."
        else:
            user.avatar_icon = avatar_icon
    if problems:
        session.rollback()
        raise field_error(422, "validation_error", "Profil güncellenemedi.", problems)
    session.commit()
    session.refresh(user)
    return user


def change_password(
    session: Session, user: User, keep: UserSession, *, current: str, new: str
) -> None:
    """Şifreyi değiştirir ve bu oturum dışındaki tüm oturumları kapatır."""
    if not verify_password(current, user.password_hash):
        raise field_error(403, "invalid_credentials", "Mevcut şifre hatalı.",
                          {"current_password": "Mevcut şifre hatalı."})
    if p := password_problem(new, username=user.username, email=user.email):
        raise field_error(422, "validation_error", "Yeni şifre uygun değil.", {"new_password": p})
    user.password_hash = hash_password(new)
    session.execute(
        delete(UserSession).where(
            UserSession.user_id == user.id, UserSession.token_hash != keep.token_hash
        )
    )
    session.commit()


# --------------------------------------------------------------------------- yönetim


def set_role(session: Session, username: str, role: Literal["member", "admin"]) -> User:
    user = session.scalar(select(User).where(User.username == username.strip().lower()))
    if user is None:
        raise CatalogError(404, "user_not_found", "Kullanıcı bulunamadı.")
    user.role = role
    if role != "admin":  # yetkisi alınan yöneticinin yönetici oturumları kapanır
        session.execute(
            delete(UserSession).where(UserSession.user_id == user.id, UserSession.kind == "admin")
        )
    session.commit()
    return user
