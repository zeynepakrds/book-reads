"""Slug üretimi (docs/06 Bölüm 5).

Web'deki ``slugify`` (``web/lib/utils.ts``) ile aynı sonucu verecek şekilde
yazılmıştır; böylece panelden ve API'den eklenen kitapların adresleri tutarlı olur.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

from app.core.books.constants import SLUG_GENERATED_MAX, SLUG_PATTERN
from app.core.books.text import tr_lower

_TR_MAP = str.maketrans(
    {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"}
)
_SLUG_RE = re.compile(SLUG_PATTERN)


def is_valid_slug(value: str, *, max_length: int = 80) -> bool:
    return 0 < len(value) <= max_length and bool(_SLUG_RE.match(value))


def slugify(text: str, *, max_length: int = SLUG_GENERATED_MAX) -> str:
    """Başlıktan slug üretir. Boş kalırsa ``""`` döner.

    >>> slugify("Suç ve Ceza")
    'suc-ve-ceza'
    >>> slugify("İnce Memed")
    'ince-memed'
    """
    s = tr_lower(unicodedata.normalize("NFC", text)).translate(_TR_MAP)
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    if len(s) > max_length:
        cut = s[:max_length]
        # Kelime ortasında kesme: son tireye kadar geri git (tire yoksa sert kes).
        if s[max_length] != "-" and "-" in cut:
            cut = cut[: cut.rindex("-")]
        s = cut.strip("-")
    return s


def unique_slug(
    title: str,
    exists: Callable[[str], bool],
    *,
    fallback_id: str,
    max_length: int = SLUG_GENERATED_MAX,
) -> str:
    """Çakışmayan bir slug üretir: ``base``, ``base-2``, ``base-3``…

    ``exists(slug)`` slug'ın kullanımda olup olmadığını söyler.
    Başlıktan slug çıkmazsa ``kitap-<fallback_id'nin ilk 8 hanesi>`` kullanılır.
    """
    base = slugify(title, max_length=max_length)
    if not base:
        base = "kitap-" + re.sub(r"[^a-z0-9]", "", fallback_id.lower())[:8]
    if not exists(base):
        return base
    n = 2
    while True:
        suffix = f"-{n}"
        stem = base[: max_length - len(suffix)].rstrip("-")
        candidate = stem + suffix
        if not exists(candidate):
            return candidate
        n += 1
