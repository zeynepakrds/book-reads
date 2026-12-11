"""Kitap kataloğu sabitleri.

Değerler web uygulamasıyla aynı olmalıdır:
- kategoriler: ``web/lib/categories.ts``
- kapak desenleri: ``web/lib/types.ts`` (``CoverPattern``)

Yeni bir değer iki tarafta birlikte eklenir (bkz. ``docs/06`` Bölüm 2).
"""

from __future__ import annotations

CATEGORIES: tuple[str, ...] = ("distopya", "dunya-klasikleri", "turk-edebiyati", "ilham")

COVER_PATTERNS: tuple[str, ...] = (
    "grid",
    "dots",
    "circle",
    "sun",
    "arc",
    "diag",
    "stripes",
    "wave",
)

SOURCES: tuple[str, ...] = ("manual", "google_books")

# Alan sınırları (docs/06 Bölüm 2 ve web yönetim formu)
SLUG_MAX = 80
#: Otomatik üretilen slug'lar web yönetim formunun sınırına (60) uyar.
SLUG_GENERATED_MAX = 60
TITLE_MAX = 300
AUTHOR_MAX = 200
AUTHORS_MAX_COUNT = 20
PUBLISHER_MAX = 200
TAGLINE_MAX = 160
SUMMARY_MAX_PARAGRAPHS = 6
SUMMARY_PARAGRAPH_MAX = 3000
IDEAS_MAX = 4
IDEA_TITLE_MAX = 60
IDEA_TEXT_MAX = 240
PAGE_COUNT_MIN, PAGE_COUNT_MAX = 1, 10000
YEAR_MIN, YEAR_MAX = -800, 2100
READ_MINUTES_MIN, READ_MINUTES_MAX = 1, 60
DIFFICULTY_MIN, DIFFICULTY_MAX = 1, 3

UNKNOWN_AUTHOR = "Bilinmeyen yazar"

SLUG_PATTERN = r"^[a-z0-9]+(-[a-z0-9]+)*$"
HEX_COLOR_PATTERN = r"^#[0-9a-fA-F]{6}$"
