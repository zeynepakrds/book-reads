"""Arkadaşlık uçlarının istek/yanıt şemaları (docs/13)."""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field

from app.core.friends.rules import Relation

_STRICT = ConfigDict(extra="forbid")


class UsernameRequest(BaseModel):
    """İstek gönderme ve engelleme ortak gövdesi."""

    model_config = _STRICT

    #: Üst sınır kayıt uçlarıyla aynı; asıl doğrulama servis katmanında yapılır.
    username: str = Field(max_length=40)


class FriendProfile(BaseModel):
    """Karşı tarafın herkese açık bilgisi. E-posta ve iç kimlik burada YOKTUR."""

    username: str
    display_name: str
    avatar_color: str
    avatar_icon: str


class FriendOut(FriendProfile):
    friendship_id: uuid.UUID
    #: Arkadaşlığın kurulduğu an.
    since: datetime


class FriendRequestOut(FriendProfile):
    friendship_id: uuid.UUID
    created_at: datetime


class FriendsOverview(BaseModel):
    friends: list[FriendOut]
    incoming: list[FriendRequestOut]
    outgoing: list[FriendRequestOut]


class SearchHitOut(FriendProfile):
    relation: Relation


class SearchResults(BaseModel):
    results: list[SearchHitOut]


class BlockOut(FriendProfile):
    created_at: datetime


class BlockList(BaseModel):
    blocks: list[BlockOut]
