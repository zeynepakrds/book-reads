"""Üyelik uçlarının istek/yanıt şemaları (docs/10)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.auth.passwords import PASSWORD_MAX

_STRICT = ConfigDict(extra="forbid")


class RegisterRequest(BaseModel):
    model_config = _STRICT

    username: str = Field(max_length=40)
    email: str = Field(max_length=260)
    password: str = Field(max_length=PASSWORD_MAX + 1)
    #: Kullanım kurallarının kabulü (web'deki "kurallar" kutusu). ``true`` olmalı.
    accept_terms: bool


class LoginRequest(BaseModel):
    model_config = _STRICT

    #: Kullanıcı adı ya da e-posta.
    identifier: str = Field(max_length=260)
    password: str = Field(max_length=PASSWORD_MAX + 1)
    #: "Beni hatırla": 30 gün; değilse 12 saat. Yönetici girişinde yok sayılır.
    remember: bool = False


class ProfileUpdate(BaseModel):
    model_config = _STRICT

    display_name: str | None = Field(default=None, max_length=100)
    avatar_color: str | None = Field(default=None, max_length=7)
    avatar_icon: str | None = Field(default=None, max_length=20)


class PasswordChange(BaseModel):
    model_config = _STRICT

    current_password: str = Field(max_length=PASSWORD_MAX + 1)
    new_password: str = Field(max_length=PASSWORD_MAX + 1)


class UserOut(BaseModel):
    """Oturumdaki kullanıcı. Oyun verisi (XP, seri, rozet) gamification uçlarından gelir."""

    id: uuid.UUID
    username: str
    email: str
    display_name: str
    avatar_color: str
    avatar_icon: str
    role: Literal["member", "admin"]
    created_at: datetime
    last_login_at: datetime | None


class SessionOut(BaseModel):
    #: Yalnızca oturum açılırken bir kez döner; sunucuda saklanmaz.
    token: str
    kind: Literal["member", "admin"]
    expires_at: datetime
    #: Çerez kalıcı olmalı mı ("beni hatırla")? Değilse tarayıcı kapanınca silinir.
    persistent: bool


class AuthResponse(BaseModel):
    user: UserOut
    session: SessionOut


class SessionInfo(BaseModel):
    #: Oturumun kısa kimliği (özetin ilk 12 karakteri); anahtar değildir.
    id: str
    kind: Literal["member", "admin"]
    current: bool
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    user_agent: str | None
    ip: str | None


class SessionList(BaseModel):
    sessions: list[SessionInfo]


class RevokeResult(BaseModel):
    revoked: int
