"""Türkçeye duyarlı metin yardımcıları: temizleme, arama için katlama, sıralama.

Python'un ``str.lower()`` işlevi Türkçe ``I/İ`` harflerini doğru çevirmez
(``"I".lower() == "i"``, ``"İ".lower() == "i̇"``). Bu modül o harfleri önce
elle çevirir.
"""

from __future__ import annotations

import html
import re
import unicodedata

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})

# Görünmez kontrol ve yön karakterleri (satır sonu ve sekme hariç).
_CONTROL = re.compile(
    "[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f\u200b-\u200f\u202a-\u202e\u2066-\u2069]"
)
_TAG = re.compile(r"<[^>]*>")
_BLOCK_BREAK = re.compile(r"<\s*(?:br|/p|/div|/li)\s*(?:/\s*)?>", re.IGNORECASE)
_SPACES = re.compile(r"[ \t\f\v]+")


def tr_lower(text: str) -> str:
    """Türkçe kurallarıyla küçük harfe çevirir (``I→ı``, ``İ→i``)."""
    return text.translate(_TR_LOWER).lower()


def clean_text(value: str, *, multiline: bool = False) -> str:
    """Kontrol karakterlerini atar, boşlukları sadeleştirir, NFC'ye çevirir."""
    s = unicodedata.normalize("NFC", value)
    s = _CONTROL.sub("", s).replace("\r\n", "\n").replace("\r", "\n")
    if multiline:
        s = "\n".join(_SPACES.sub(" ", line).strip() for line in s.split("\n"))
        s = re.sub(r"\n{3,}", "\n\n", s)
    else:
        s = re.sub(r"\s+", " ", s)
    return s.strip()


def strip_html(value: str) -> str:
    """Google açıklamalarındaki HTML etiketlerini atar, varlıkları çözer."""
    s = _BLOCK_BREAK.sub("\n", value)
    s = _TAG.sub("", s)
    s = html.unescape(s)
    return clean_text(s, multiline=True)


def fold(text: str) -> str:
    """Arama için katlama: küçük harf, aksansız, ``ı→i``.

    ``fold("İnce Memed") == fold("ince memed") == "ince memed"``
    ``fold("Kürk") == "kurk"``, ``fold("Saint-Exupéry") == "saint-exupery"``
    """
    s = tr_lower(unicodedata.normalize("NFC", text)).replace("ı", "i")
    s = unicodedata.normalize("NFKD", s)
    s = "".join(ch for ch in s if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", s).strip()


# Türk alfabesi sırası. Listede olmayan harfler, aksanları atıldıktan sonra
# en yakın temel harfin yerine konur; diğer karakterler sona yakın sıralanır.
_TR_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"
_LATIN_EXTRA = "qwx"  # Türk alfabesinde yok; ilgili harflerin hemen ardına konur.
_ORDER: dict[str, str] = {}
_rank = 0
for _ch in _TR_ALPHABET:
    _ORDER[_ch] = f"{_rank:02d}"
    _rank += 1
    if _ch == "p":
        _ORDER["q"] = f"{_rank:02d}"
        _rank += 1
    if _ch == "v":
        _ORDER["w"] = f"{_rank:02d}"
        _ORDER["x"] = f"{_rank + 1:02d}"
        _rank += 2
del _ch, _rank


def sort_key(text: str) -> str:
    """Türk alfabesine göre sıralama anahtarı (veritabanında saklanır).

    Rakamlar harflerden önce gelir; ``ç`` ``c``'den, ``ı`` ``h``'den sonra gelir.
    """
    out: list[str] = []
    for ch in tr_lower(unicodedata.normalize("NFC", text)):
        if ch in _ORDER:
            out.append("1" + _ORDER[ch])
        elif ch.isdigit():
            out.append("0" + ch + "0")
        elif ch.isspace() or ch in "-_.,:;'\"!?()":
            # Kelime arası: harflerden önce (``"ana fikir" < "anadolu"``).
            out.append("000")
        else:
            base = "".join(
                c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c)
            )
            out.append("1" + _ORDER[base] if base in _ORDER else "2" + f"{ord(ch) % 100:02d}")
    return "".join(out)[:600]
