"""Arkadaşlık kuralları (docs/13). Veritabanından ve HTTP'den bağımsızdır."""

from app.core.friends.rules import (
    MAX_FRIENDS,
    MAX_PENDING_OUT,
    SEARCH_LIMIT,
    SEARCH_MAX,
    SEARCH_MIN,
    Relation,
    Status,
    other_of,
    pair_of,
    relation_of,
    search_term,
)

__all__ = [
    "MAX_FRIENDS",
    "MAX_PENDING_OUT",
    "SEARCH_LIMIT",
    "SEARCH_MAX",
    "SEARCH_MIN",
    "Relation",
    "Status",
    "other_of",
    "pair_of",
    "relation_of",
    "search_term",
]
