"""Oturum anahtarları: 256 bit rastgele, veritabanında yalnızca SHA-256 özeti.

Biçim web ile aynıdır (43 karakter base64url), özet hex'tir.
"""

from __future__ import annotations

import hashlib
import re
import secrets

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
