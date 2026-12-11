"""ISBN-10 / ISBN-13 doğrulama ve dönüştürme."""

from __future__ import annotations

import re

_NON_ISBN = re.compile(r"[\s-]")


def normalize(value: str) -> str:
    """Boşluk ve tireleri atar, ``x`` harfini büyütür."""
    return _NON_ISBN.sub("", value).upper()


def is_valid_isbn13(value: str) -> bool:
    if not re.fullmatch(r"97[89]\d{10}", value):
        return False
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(value[:12]))
    return (10 - total % 10) % 10 == int(value[12])


def is_valid_isbn10(value: str) -> bool:
    if not re.fullmatch(r"\d{9}[\dX]", value):
        return False
    total = sum((10 - i) * (10 if ch == "X" else int(ch)) for i, ch in enumerate(value))
    return total % 11 == 0


def isbn10_to_13(value: str) -> str:
    """Geçerli bir ISBN-10'u ISBN-13'e çevirir (``978`` önekiyle)."""
    core = "978" + value[:9]
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(core))
    return core + str((10 - total % 10) % 10)


def parse(value: str) -> str | None:
    """Girdi geçerli bir ISBN ise ISBN-13 biçimini, değilse ``None`` döner."""
    s = normalize(value)
    if is_valid_isbn13(s):
        return s
    if is_valid_isbn10(s):
        return isbn10_to_13(s)
    return None
