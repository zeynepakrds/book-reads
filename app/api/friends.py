"""Arkadaşlık uçları: ``/api/v1/friends`` (docs/13 Bölüm 4).

Hepsi üye oturumu ister. Yönetici oturumu üye yetkisi vermez; bu, üyelik
uçlarındaki (docs/10) davranışla aynıdır.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.api.deps import current_member, get_session
from app.api.friends_schemas import (
    BlockList,
    BlockOut,
    FriendOut,
    FriendRequestOut,
    FriendsOverview,
    SearchHitOut,
    SearchResults,
    UsernameRequest,
)
from app.api.schemas import ErrorResponse
from app.core.rate_limit import SlidingWindowLimiter
from app.db.users import User, UserSession
from app.services import friends as svc
from app.services.books import CatalogError

SessionDep = Annotated[Session, Depends(get_session)]
MemberDep = Annotated[tuple[User, UserSession], Depends(current_member)]

_ERRORS = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    429: {"model": ErrorResponse},
}

router = APIRouter(prefix="/api/v1/friends", tags=["friends"], responses=_ERRORS)


def _friend_out(entry: svc.FriendEntry) -> FriendOut:
    return FriendOut(
        friendship_id=entry.friendship_id, since=entry.since, **vars(entry.profile)
    )


def _request_out(entry: svc.RequestEntry) -> FriendRequestOut:
    return FriendRequestOut(
        friendship_id=entry.friendship_id, created_at=entry.created_at, **vars(entry.profile)
    )


def _check_request_rate(request: Request, user: User) -> None:
    """Üye başına saatlik istek sınırı (spam ve kullanıcı adı taramasına karşı)."""
    limiter: SlidingWindowLimiter = request.app.state.friend_request_limiter
    key = str(user.id)
    if not limiter.hit(key):
        raise CatalogError(
            429,
            "too_many_attempts",
            "Bu saat içinde çok fazla istek gönderdin. Biraz sonra tekrar dene.",
            headers={"Retry-After": str(max(1, limiter.retry_after(key)))},
        )


# --------------------------------------------------------------------------- okuma


@router.get("", summary="Arkadaşlar ve istekler")
def list_friends(session: SessionDep, member: MemberDep) -> FriendsOverview:
    data = svc.overview(session, member[0])
    return FriendsOverview(
        friends=[_friend_out(f) for f in data.friends],
        incoming=[_request_out(r) for r in data.incoming],
        outgoing=[_request_out(r) for r in data.outgoing],
    )


@router.get("/search", summary="Kullanıcı ara")
def search(
    session: SessionDep,
    member: MemberDep,
    q: Annotated[str, Query(max_length=60, description="Kullanıcı adının başı")],
) -> SearchResults:
    hits = svc.search_users(session, member[0], q)
    return SearchResults(
        results=[SearchHitOut(relation=h.relation, **vars(h.profile)) for h in hits]
    )


# --------------------------------------------------------------------------- istekler


@router.post(
    "/requests", status_code=status.HTTP_201_CREATED, summary="Arkadaşlık isteği gönder"
)
def send_request(
    request: Request, session: SessionDep, member: MemberDep, body: UsernameRequest
) -> FriendsOverview:
    _check_request_rate(request, member[0])
    svc.send_request(session, member[0], body.username)
    return list_friends(session, member)


@router.post("/requests/{friendship_id}/accept", summary="Gelen isteği kabul et")
def accept_request(
    session: SessionDep, member: MemberDep, friendship_id: uuid.UUID
) -> FriendsOverview:
    svc.respond_request(session, member[0], friendship_id, accept=True)
    return list_friends(session, member)


@router.post("/requests/{friendship_id}/decline", summary="Gelen isteği reddet")
def decline_request(
    session: SessionDep, member: MemberDep, friendship_id: uuid.UUID
) -> FriendsOverview:
    svc.respond_request(session, member[0], friendship_id, accept=False)
    return list_friends(session, member)


@router.delete(
    "/requests/{friendship_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Gönderdiğin isteği geri çek",
)
def cancel_request(session: SessionDep, member: MemberDep, friendship_id: uuid.UUID) -> Response:
    svc.cancel_request(session, member[0], friendship_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/{friendship_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Arkadaşlıktan çık"
)
def remove_friend(session: SessionDep, member: MemberDep, friendship_id: uuid.UUID) -> Response:
    svc.remove_friend(session, member[0], friendship_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --------------------------------------------------------------------------- engelleme


@router.get("/blocks", summary="Engellediklerin")
def list_blocks(session: SessionDep, member: MemberDep) -> BlockList:
    return BlockList(
        blocks=[
            BlockOut(created_at=b.created_at, **vars(b.profile))
            for b in svc.list_blocks(session, member[0])
        ]
    )


@router.post("/blocks", status_code=status.HTTP_201_CREATED, summary="Bir okuru engelle")
def block(session: SessionDep, member: MemberDep, body: UsernameRequest) -> BlockList:
    svc.block_user(session, member[0], body.username)
    return list_blocks(session, member)


@router.delete(
    "/blocks/{username}", status_code=status.HTTP_204_NO_CONTENT, summary="Engeli kaldır"
)
def unblock(session: SessionDep, member: MemberDep, username: str) -> Response:
    svc.unblock_user(session, member[0], username)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
