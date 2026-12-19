"""Arkadaşlık iş mantığı: istek, kabul, ret, engelleme, listeleme (docs/13).

HTTP'den bağımsızdır; hatalar ``CatalogError`` olarak yükseltilir ve API
katmanında docs/06 Bölüm 3.7'deki hata gövdesine çevrilir.

Gizlilik: hiçbir işlev e-posta, iç kimlik ya da şifre özeti döndürmez. Bir kayıt
üzerinde yetkisiz işlem denenirse 403 değil 404 döner; böylece kaydın var olup
olmadığı sızdırılmaz.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.friends.rules import (
    MAX_FRIENDS,
    MAX_PENDING_OUT,
    SEARCH_LIMIT,
    Relation,
    other_of,
    pair_of,
    relation_of,
    search_term,
)
from app.db.friends import Friendship
from app.db.users import User
from app.services.auth import aware, utcnow
from app.services.books import CatalogError

# --------------------------------------------------------------------------- hatalar


def _user_not_found() -> CatalogError:
    return CatalogError(404, "user_not_found", "Bu kullanıcı adıyla bir okur bulunamadı.")


def _request_not_found() -> CatalogError:
    return CatalogError(404, "friend_request_not_found", "İstek bulunamadı.")


def _friendship_not_found() -> CatalogError:
    return CatalogError(404, "friendship_not_found", "Arkadaşlık bulunamadı.")


def _friend_limit() -> CatalogError:
    return CatalogError(
        409, "friend_limit_reached", f"En fazla {MAX_FRIENDS} arkadaşın olabilir."
    )


def _pending_limit() -> CatalogError:
    return CatalogError(
        429,
        "pending_limit_reached",
        "Bekleyen çok fazla isteğin var. Önce bazılarının cevaplanmasını bekle.",
    )


# --------------------------------------------------------------------------- yardımcılar


@dataclass(frozen=True)
class Profile:
    """Karşı tarafın herkese açık bilgisi. E-posta ve iç kimlik burada yoktur."""

    username: str
    display_name: str
    avatar_color: str
    avatar_icon: str


@dataclass(frozen=True)
class FriendEntry:
    friendship_id: uuid.UUID
    profile: Profile
    since: datetime


@dataclass(frozen=True)
class RequestEntry:
    friendship_id: uuid.UUID
    profile: Profile
    created_at: datetime


@dataclass(frozen=True)
class Overview:
    friends: list[FriendEntry]
    incoming: list[RequestEntry]
    outgoing: list[RequestEntry]


@dataclass(frozen=True)
class SearchHit:
    profile: Profile
    relation: Relation


@dataclass(frozen=True)
class BlockEntry:
    profile: Profile
    created_at: datetime


def _profile(user: User) -> Profile:
    return Profile(
        username=user.username,
        display_name=user.display_name,
        avatar_color=user.avatar_color,
        avatar_icon=user.avatar_icon,
    )


def _find_user(session: Session, username: str) -> User | None:
    """Kullanıcı adına göre üyeyi bulur; pasif hesaplar da döner."""
    return session.execute(
        select(User).where(User.username == username.strip().lower())
    ).scalar_one_or_none()


def _active_user(session: Session, username: str) -> User:
    """Kullanıcı adına göre AKTİF üyeyi bulur. Yoksa 404.

    Pasif hesaplar da bulunamamış sayılır: hesabın var olduğu bilgisi
    dışarıya verilmez.
    """
    found = _find_user(session, username)
    if found is None or not found.is_active:
        raise _user_not_found()
    return found


def _find_pair(session: Session, a: uuid.UUID, b: uuid.UUID) -> Friendship | None:
    low, high = pair_of(a, b)
    return session.execute(
        select(Friendship).where(
            Friendship.user_low_id == low, Friendship.user_high_id == high
        )
    ).scalar_one_or_none()


def _involving(me: uuid.UUID):
    return or_(Friendship.user_low_id == me, Friendship.user_high_id == me)


def _count_friends(session: Session, me: uuid.UUID) -> int:
    return session.execute(
        select(func.count())
        .select_from(Friendship)
        .where(Friendship.status == "accepted", _involving(me))
    ).scalar_one()


def _count_pending_out(session: Session, me: uuid.UUID) -> int:
    return session.execute(
        select(func.count())
        .select_from(Friendship)
        .where(Friendship.status == "pending", Friendship.requester_id == me)
    ).scalar_one()


def _guard_friend_limit(session: Session, *users: uuid.UUID) -> None:
    """Sınır iki taraf için de kontrol edilir: dolu olan taraf arkadaş edinemez."""
    for user_id in users:
        if _count_friends(session, user_id) >= MAX_FRIENDS:
            raise _friend_limit()


def _row_for(session: Session, me: uuid.UUID, friendship_id: uuid.UUID) -> Friendship | None:
    return session.execute(
        select(Friendship).where(Friendship.id == friendship_id, _involving(me))
    ).scalar_one_or_none()


# --------------------------------------------------------------------------- istekler


def send_request(session: Session, me: User, username: str) -> Friendship:
    """Arkadaşlık isteği gönderir.

    Karşı taraf bana zaten istek göndermişse istek otomatik kabul edilir:
    iki taraf da istiyor demektir, ikinci bir onay istemenin anlamı yok.
    """
    target = _active_user(session, username)
    if target.id == me.id:
        raise CatalogError(422, "self_friendship", "Kendine arkadaşlık isteği gönderemezsin.")

    existing = _find_pair(session, me.id, target.id)
    if existing is not None:
        return _continue_existing(session, me, target, existing)

    if _count_pending_out(session, me.id) >= MAX_PENDING_OUT:
        raise _pending_limit()
    _guard_friend_limit(session, me.id, target.id)

    low, high = pair_of(me.id, target.id)
    row = Friendship(
        id=uuid.uuid4(),
        user_low_id=low,
        user_high_id=high,
        requester_id=me.id,
        status="pending",
        created_at=utcnow(),
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        # İki istek aynı anda geldi: benzersizlik kısıtı ikincisini durdurdu.
        session.rollback()
        again = _find_pair(session, me.id, target.id)
        if again is None:  # pragma: no cover - başka bir kısıt bozulduysa
            raise
        return _continue_existing(session, me, target, again)
    session.refresh(row)
    return row


def _continue_existing(
    session: Session, me: User, target: User, row: Friendship
) -> Friendship:
    """Çift için zaten bir satır varken isteğin ne olacağını belirler."""
    if row.status == "blocked":
        # Engeli kimin koyduğu söylenmez; iki tarafa da aynı mesaj gider.
        raise CatalogError(
            409, "request_blocked", "Bu okura şu anda arkadaşlık isteği gönderemezsin."
        )
    if row.status == "accepted":
        raise CatalogError(409, "already_friends", "Zaten arkadaşsınız.")
    if row.requester_id == me.id:
        raise CatalogError(
            409, "request_already_sent", "Bu okura zaten bir istek gönderdin."
        )

    # Karşı taraf bana göndermiş, ben de ona gönderiyorum: doğrudan kabul.
    _guard_friend_limit(session, me.id, target.id)
    row.status = "accepted"
    row.responded_at = utcnow()
    session.commit()
    session.refresh(row)
    return row


def respond_request(
    session: Session, me: User, friendship_id: uuid.UUID, *, accept: bool
) -> Friendship | None:
    """Gelen isteği kabul eder ya da reddeder. Yalnızca isteği ALAN taraf yapabilir.

    Reddedilen istek silinir (geçmiş tutulmaz) ve ``None`` döner.
    """
    row = _row_for(session, me.id, friendship_id)
    if row is None or row.status != "pending" or row.requester_id == me.id:
        raise _request_not_found()

    if not accept:
        session.delete(row)
        session.commit()
        return None

    _guard_friend_limit(session, row.user_low_id, row.user_high_id)
    row.status = "accepted"
    row.responded_at = utcnow()
    session.commit()
    session.refresh(row)
    return row


def cancel_request(session: Session, me: User, friendship_id: uuid.UUID) -> None:
    """Gönderdiğin bekleyen isteği geri çeker."""
    row = _row_for(session, me.id, friendship_id)
    if row is None or row.status != "pending" or row.requester_id != me.id:
        raise _request_not_found()
    session.delete(row)
    session.commit()


def remove_friend(session: Session, me: User, friendship_id: uuid.UUID) -> None:
    """Arkadaşlıktan çıkar. İki taraftan biri yapabilir."""
    row = _row_for(session, me.id, friendship_id)
    if row is None or row.status != "accepted":
        raise _friendship_not_found()
    session.delete(row)
    session.commit()


# --------------------------------------------------------------------------- engelleme


def block_user(session: Session, me: User, username: str) -> Friendship:
    """Bir okuru engeller. Varsa arkadaşlık ya da bekleyen istek düşer."""
    target = _active_user(session, username)
    if target.id == me.id:
        raise CatalogError(422, "self_friendship", "Kendini engelleyemezsin.")

    row = _find_pair(session, me.id, target.id)
    if row is not None:
        return _block_existing(session, me, row)

    now = utcnow()
    low, high = pair_of(me.id, target.id)
    row = Friendship(
        id=uuid.uuid4(),
        user_low_id=low,
        user_high_id=high,
        requester_id=me.id,
        status="blocked",
        blocked_by_id=me.id,
        created_at=now,
        responded_at=now,
    )
    session.add(row)
    try:
        session.commit()
    except IntegrityError:
        # Aynı anda bu çift için başka bir satır açıldı: onu engele çevir.
        session.rollback()
        again = _find_pair(session, me.id, target.id)
        if again is None:  # pragma: no cover - başka bir kısıt bozulduysa
            raise
        return _block_existing(session, me, again)
    session.refresh(row)
    return row


def _block_existing(session: Session, me: User, row: Friendship) -> Friendship:
    """Çift için zaten bir satır varken engelleme."""
    if row.status == "blocked":
        if row.blocked_by_id == me.id:
            raise CatalogError(409, "already_blocked", "Bu okuru zaten engelledin.")
        # Karşı taraf beni engellemiş. Çift için tek satır tutulduğundan ikinci
        # bir engel yazılamaz (docs/13 Bölüm 3). Mesaj engelden söz etmez.
        raise CatalogError(
            409, "request_blocked", "Bu okurla şu anda etkileşim kurulamıyor."
        )
    row.status = "blocked"
    row.blocked_by_id = me.id
    row.responded_at = utcnow()
    session.commit()
    session.refresh(row)
    return row


def unblock_user(session: Session, me: User, username: str) -> None:
    """Engeli kaldırır. Yalnızca engeli koyan taraf yapabilir.

    Hesabı sonradan pasifleşen okurun engeli de kaldırılabilir. Engellemediğim
    pasif bir okur ise hiç yokmuş gibi yanıtlanır.
    """
    target = _find_user(session, username)
    if target is None:
        raise _user_not_found()
    row = _find_pair(session, me.id, target.id)
    if row is None or row.status != "blocked" or row.blocked_by_id != me.id:
        if not target.is_active:
            raise _user_not_found()
        raise CatalogError(404, "block_not_found", "Böyle bir engel yok.")
    session.delete(row)
    session.commit()


# --------------------------------------------------------------------------- okuma


def _profiles_of(session: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, User]:
    if not ids:
        return {}
    rows = session.execute(select(User).where(User.id.in_(ids))).scalars().all()
    return {u.id: u for u in rows}


def overview(session: Session, me: User) -> Overview:
    """Arkadaşlar, gelen ve bekleyen giden istekler (docs/13 Bölüm 4.1)."""
    rows = (
        session.execute(
            select(Friendship).where(Friendship.status != "blocked", _involving(me.id))
        )
        .scalars()
        .all()
    )
    users = _profiles_of(session, {other_of(r.user_low_id, r.user_high_id, me.id) for r in rows})

    friends: list[FriendEntry] = []
    incoming: list[RequestEntry] = []
    outgoing: list[RequestEntry] = []
    for row in rows:
        other = users.get(other_of(row.user_low_id, row.user_high_id, me.id))
        if other is None:  # pragma: no cover - kullanıcı silinmişse (CASCADE ile olmaz)
            continue
        profile = _profile(other)
        if row.status == "accepted":
            friends.append(
                FriendEntry(
                    friendship_id=row.id,
                    profile=profile,
                    since=aware(row.responded_at or row.created_at),
                )
            )
        else:
            entry = RequestEntry(
                friendship_id=row.id, profile=profile, created_at=aware(row.created_at)
            )
            (outgoing if row.requester_id == me.id else incoming).append(entry)

    friends.sort(key=lambda f: (f.profile.display_name.lower(), f.profile.username))
    incoming.sort(key=lambda r: r.created_at, reverse=True)
    outgoing.sort(key=lambda r: r.created_at, reverse=True)
    return Overview(friends=friends, incoming=incoming, outgoing=outgoing)


def list_blocks(session: Session, me: User) -> list[BlockEntry]:
    """Benim engellediklerim. Beni engelleyenler burada görünmez."""
    rows = (
        session.execute(
            select(Friendship).where(Friendship.status == "blocked", Friendship.blocked_by_id == me.id)
        )
        .scalars()
        .all()
    )
    users = _profiles_of(session, {other_of(r.user_low_id, r.user_high_id, me.id) for r in rows})
    out = [
        BlockEntry(
            profile=_profile(users[other_of(r.user_low_id, r.user_high_id, me.id)]),
            created_at=aware(r.responded_at or r.created_at),
        )
        for r in rows
        if other_of(r.user_low_id, r.user_high_id, me.id) in users
    ]
    out.sort(key=lambda b: b.created_at, reverse=True)
    return out


def search_users(session: Session, me: User, query: str) -> list[SearchHit]:
    """Kullanıcı adının başına göre arama (docs/13 Bölüm 4.2).

    Terim çok kısa ya da çok uzunsa hata değil, boş liste döner: kullanıcı
    yazmaya devam ederken her tuşta hata görmemeli.
    """
    term = search_term(query)
    if term is None:
        return []

    candidates = (
        session.execute(
            select(User)
            .where(
                # Kullanıcı adında "_" geçerli bir karakterdir; LIKE jokeri sayılmasın.
                User.username.startswith(term, autoescape=True),
                User.is_active.is_(True),
                User.id != me.id,
            )
            # Tam eşleşme en üstte, sonra kullanıcı adına göre.
            .order_by((User.username == term).desc(), User.username)
            .limit(SEARCH_LIMIT * 2)
        )
        .scalars()
        .all()
    )
    if not candidates:
        return []

    pairs = {
        (r.user_low_id, r.user_high_id): r
        for r in session.execute(select(Friendship).where(_involving(me.id))).scalars().all()
    }

    hits: list[SearchHit] = []
    for user in candidates:
        row = pairs.get(pair_of(me.id, user.id))
        relation = relation_of(
            row.status if row else None,  # type: ignore[arg-type]
            row.requester_id if row else None,
            row.blocked_by_id if row else None,
            me.id,
        )
        # Beni engelleyenler sonuçlarda çıkmaz; kendi engellediklerim çıkar.
        if row is not None and row.status == "blocked" and relation != "blocked":
            continue
        hits.append(SearchHit(profile=_profile(user), relation=relation))
        if len(hits) == SEARCH_LIMIT:
            break
    return hits
