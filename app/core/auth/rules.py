"""Üyelik kuralları. Web uygulamasıyla AYNI olmalıdır; kaynaklar:

- kullanıcı adı, e-posta, ayrılmış adlar: ``web/lib/server/users.ts``
- görünen ad, avatar renk/simgeleri, varsayılanlar: ``web/lib/settings.ts``
- oturum süreleri: ``web/lib/server/users.ts`` ve ``web/lib/auth-constants.ts``
- giriş/kayıt deneme sınırları: ``web/app/(auth)/actions.ts``

Farklar ``tests/test_books/test_auth_core.py`` ile yakalanır.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import timedelta

USERNAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9_.]{1,18}[a-z0-9])$")
EMAIL_RE = re.compile(
    r'^[^\s@<>()\[\]\\,;:"]{1,64}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?'
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,24}$"
)
EMAIL_MAX = 254

RESERVED_USERNAMES = frozenset(
    {
        "admin", "administrator", "yonetici", "yonetim", "root", "sistem", "system", "destek",
        "support", "ayrac", "moderator", "mod", "misafir", "guest", "null", "undefined", "giris",
        "uye-ol", "api",
    }
)

NAME_MIN, NAME_MAX = 2, 24
# Web: /^[\p{L}\p{N} ._-]+$/u. Python'da \w = Unicode harf + rakam + "_" (aynı küme).
_NAME_CHARS = re.compile(r"^[\w .-]+$")

AVATAR_COLORS = (
    "#5b4cf0", "#f0476f", "#13a08f", "#ff8a3d", "#9b5cf6", "#2f9fe0", "#d99a0b", "#26213f",
)
AVATAR_ICONS = ("kedi", "kopek", "tavsan", "sincap", "kus", "balik", "kaplumbaga", "panda", "harf")
DEFAULT_COLOR = "#5b4cf0"
DEFAULT_ICON = "kedi"

# Oturumlar
MEMBER_SHORT = timedelta(hours=12)
MEMBER_REMEMBER = timedelta(days=30)
MEMBER_MAX_SESSIONS = 10
ADMIN_MAX_AGE = timedelta(hours=8)
ADMIN_IDLE = timedelta(minutes=45)
ADMIN_MAX_SESSIONS = 5
#: Son görülme zamanı en fazla bu sıklıkla yazılır (her istekte yazmamak için).
LAST_SEEN_EVERY = timedelta(minutes=2)

# Deneme sınırları (pencere, sınır)
LOGIN_WINDOW = 15 * 60
LOGIN_PER_IP = 10
LOGIN_PER_IDENTIFIER = 8
LOGIN_TOTAL = 300
REGISTER_WINDOW = 60 * 60
REGISTER_PER_IP = 10


def username_problem(username: str) -> str | None:
    if not USERNAME_RE.match(username):
        return (
            "3-20 karakter: küçük harf, rakam, nokta ve alt çizgi. "
            "Harf veya rakamla başlayıp bitmeli."
        )
    if ".." in username or username in RESERVED_USERNAMES:
        return "Bu kullanıcı adı kullanılamaz."
    return None


def email_problem(email: str) -> str | None:
    if len(email) > EMAIL_MAX or not EMAIL_RE.match(email):
        return "Geçerli bir e-posta adresi yaz."
    return None


def clean_name(value: str) -> str | None:
    """Görünen adı temizler; kurala uymuyorsa ``None``.

    Harf, rakam, boşluk ve ``. _ -`` dışında karakter kabul edilmez.
    """
    name = re.sub(r"\s+", " ", unicodedata.normalize("NFC", value)).strip()
    if not NAME_MIN <= len(name) <= NAME_MAX:
        return None
    if not _NAME_CHARS.match(name):
        return None
    return name
