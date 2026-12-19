"""Şifre özeti ve şifre kuralları — web uygulamasıyla birebir uyumlu.

Özet biçimi: ``scrypt:N:r:p:tuz:özet`` (tuz ve özet base64url, dolgusuz).
Web'in (``web/lib/server/password.ts``) ürettiği özetler burada doğrulanır,
burada üretilenler de web'de doğrulanır; üyeler taşınırken şifre değişmez.

Kurallar ``web/lib/password-strength.ts`` ile aynıdır (NIST 800-63B: uzunluk
esas, yaygın ve kişisel şifreler yasak).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import secrets
import string
import unicodedata
from functools import lru_cache
from pathlib import Path

from app.core.books.text import tr_lower

PASSWORD_MIN = 10
PASSWORD_MAX = 128

#: Yeni özetlerin parametreleri (web ile aynı). Testler hız için N'yi düşürebilir.
HASH_N, HASH_R, HASH_P, KEY_LEN, SALT_LEN = 32768, 8, 1, 32, 16

# Kullanıcı bulunamasa bile aynı süre harcansın diye kullanılan sahte özet (web ile aynı).
_DUMMY_HASH = (
    "scrypt:32768:8:1:c2FsdC1mb3ItdGltaW5nLW9ubHk:AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)

_COMMON_FILE = Path(__file__).resolve().parent / "data" / "common_passwords.json"


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _derive(password: str, salt: bytes, n: int, r: int, p: int, length: int) -> bytes:
    return hashlib.scrypt(
        unicodedata.normalize("NFKC", password).encode(),
        salt=salt,
        n=n,
        r=r,
        p=p,
        dklen=length,
        maxmem=256 * n * r + 1024 * 1024,
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_LEN)
    key = _derive(password, salt, HASH_N, HASH_R, HASH_P, KEY_LEN)
    return f"scrypt:{HASH_N}:{HASH_R}:{HASH_P}:{_b64e(salt)}:{_b64e(key)}"


def _parse(stored: str) -> tuple[int, int, int, bytes, bytes] | None:
    parts = stored.split(":")
    if len(parts) != 6 or parts[0] != "scrypt":
        return None
    try:
        n, r, p = (int(x) for x in parts[1:4])
        salt, key = _b64d(parts[4]), _b64d(parts[5])
    except ValueError:
        return None
    if not (16384 <= n <= 1_048_576 and n & (n - 1) == 0 and 8 <= r <= 16 and 1 <= p <= 4):
        return None
    if len(salt) < 16 or len(key) < 32:
        return None
    return n, r, p, salt, key


def verify_password(password: str, stored: str | None) -> bool:
    """Sabit süreli doğrulama. Özet yoksa/bozuksa sahte özetle aynı iş yapılır."""
    parsed = _parse(stored or "")
    real = parsed is not None
    n, r, p, salt, key = parsed or _parse(_DUMMY_HASH)  # type: ignore[misc]
    derived = _derive(password, salt, n, r, p, len(key))
    return hmac.compare_digest(derived, key) and real


# --------------------------------------------------------------------------- kurallar


@lru_cache(maxsize=1)
def common_passwords() -> frozenset[str]:
    data = json.loads(_COMMON_FILE.read_text(encoding="utf-8"))
    return frozenset(data["passwords"])


_ROWS = (
    "0123456789012345", "abcdefghijklmnopqrstuvwxyz", "qwertyuıopğü", "qwertyuiop",
    "asdfghjklşi", "asdfghjkl", "zxcvbnmöç", "zxcvbnm",
)


_ASCII_LETTERS = frozenset(string.ascii_letters)


def strip_trailing_non_letters(text: str) -> str:
    """Sondaki ASCII harf olmayan karakterleri atar ("kelime1905!" -> "kelime").

    Web'deki ``password-strength.ts`` ile aynıdır. Düzenli ifade yerine döngü
    kullanılır: ``[\\d\\W_]+$`` gibi bir desen uzun girdilerde geri izlemeyle
    (backtracking) yavaşlar.
    """
    end = len(text)
    while end and text[end - 1] not in _ASCII_LETTERS:
        end -= 1
    return text[:end]


def is_common(pw: str) -> bool:
    lower = tr_lower(pw)
    common = common_passwords()
    if lower in common:
        return True
    # "galatasaray1905!" gibi: yaygın kelime + sonuna rakam/sembol.
    stripped = strip_trailing_non_letters(lower)
    if len(stripped) >= 3 and stripped in common:
        return True
    if pw.isascii() and pw.isdigit() and len(pw) < 16:
        return True
    if re.fullmatch(r"(.{1,4})\1+", pw):  # JS'deki gibi "." satır sonunu kapsamaz
        return True
    return len(lower) >= 6 and any(lower in row or lower in row[::-1] for row in _ROWS)


def is_personal(pw: str, *, username: str = "", email: str = "") -> bool:
    lower = tr_lower(pw)
    parts = [tr_lower(p) for p in (username, email.split("@")[0]) if len(p) >= 3]
    return any(p in lower for p in parts)


def password_problem(pw: str, *, username: str = "", email: str = "") -> str | None:
    """Sorun varsa açıklama, yoksa ``None`` (web'deki ``passwordProblem`` ile aynı)."""
    if len(pw) < PASSWORD_MIN:
        return f"Şifre en az {PASSWORD_MIN} karakter olmalı."
    if len(pw) > PASSWORD_MAX:
        return f"Şifre en fazla {PASSWORD_MAX} karakter olabilir."
    if is_common(pw):
        return "Bu şifre çok yaygın, kolayca tahmin edilir. Başka bir şey dene."
    if is_personal(pw, username=username, email=email):
        return "Şifre kullanıcı adını ya da e-postanı içermemeli."
    return None
