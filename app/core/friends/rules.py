"""Arkadaşlık kuralları: sınırlar, çift sıralaması, ilişki durumu (docs/13 Bölüm 3).

Buradaki işlevler saf işlevlerdir: veritabanı oturumu almaz, yan etkisi yoktur.
Böylece kurallar veritabanı kurmadan test edilebilir ve aynı kurallar başka bir
istemcide (web, mobil) tekrar yazılmak zorunda kalmaz.
"""

from __future__ import annotations

import uuid
from typing import Literal

#: Bir üyenin olabileceği en fazla arkadaş sayısı.
MAX_FRIENDS = 200
#: Aynı anda bekleyebilecek en fazla GİDEN istek sayısı.
MAX_PENDING_OUT = 30
#: Bir üyenin ``REQUEST_WINDOW`` saniyede gönderebileceği en fazla istek (web ile aynı).
REQUESTS_PER_HOUR = 20
REQUEST_WINDOW = 3600

#: Kullanıcı aramasında kabul edilen en kısa ve en uzun terim.
SEARCH_MIN = 2
SEARCH_MAX = 20
#: Aramada dönen en fazla sonuç.
SEARCH_LIMIT = 8

Status = Literal["pending", "accepted", "blocked"]
Relation = Literal["none", "friend", "sent", "received", "blocked"]

STATUSES: tuple[Status, ...] = ("pending", "accepted", "blocked")


def pair_of(a: uuid.UUID, b: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """İki kimliği her zaman aynı sırada döndürür: ``(küçük, büyük)``.

    Her çift için tek satır tutulmasının temeli budur: A→B ve B→A aynı
    ``(user_low_id, user_high_id)`` değerine düşer, benzersizlik kısıtı da
    ikinci satırın açılmasını veritabanı seviyesinde engeller.
    """
    return (a, b) if a < b else (b, a)


def other_of(low: uuid.UUID, high: uuid.UUID, me: uuid.UUID) -> uuid.UUID:
    """Çiftin karşı tarafı. ``me`` çiftin üyesi değilse hata verir."""
    if me == low:
        return high
    if me == high:
        return low
    raise ValueError("Kullanıcı bu çiftin üyesi değil.")


def relation_of(
    status: Status | None, requester_id: uuid.UUID | None, blocked_by_id: uuid.UUID | None, me: uuid.UUID
) -> Relation:
    """Arama sonucunda gösterilecek ilişki durumu (docs/13 Bölüm 4.2).

    Kayıt yoksa ``none``. Engel varsa yalnızca engelleyen taraf ``blocked``
    görür; engellenen taraf için ilişki ``none`` görünür, çünkü engelin
    varlığı karşı tarafa sızdırılmaz.
    """
    if status is None:
        return "none"
    if status == "blocked":
        return "blocked" if blocked_by_id == me else "none"
    if status == "accepted":
        return "friend"
    return "sent" if requester_id == me else "received"


def search_term(query: str) -> str | None:
    """Arama terimini temizler. Çok kısa ya da çok uzunsa ``None`` döner.

    ``None`` dönmesi hata değildir: çağıran boş sonuç listesi döndürür, böylece
    kullanıcı yazmaya devam ederken her tuşta hata görmez.
    """
    term = query.strip().lower()
    if len(term) < SEARCH_MIN or len(term) > SEARCH_MAX:
        return None
    return term
