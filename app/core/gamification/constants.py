"""
BookReads Gamification — Oyun Ekonomisi Sabitleri

Tüm "sihirli sayılar" burada toplanır; motor modülleri değerleri buradan okur.
7. haftada bu değerler `config/gamification.yaml` dosyasına taşınacaktır; o zaman
yalnızca bu modül değişir.

Sorumlu: Matematik Ekibi
"""
from typing import Final

# ─── XP: günlük taban XP kademeleri (azalan getiri / soft cap) ─────
# Her kademe: (kademenin son sayfası, sayfa başına XP'nin XP_SCALE katı).
# Son sayfa None ise kademe sonsuza uzanır.
#   1-100. sayfa   : 1,0 XP / sayfa
#   101-250. sayfa : 0,5 XP / sayfa
#   251+ sayfa     : 0,1 XP / sayfa
XP_SCALE: Final[int] = 10
XP_TIERS: Final[tuple[tuple[int | None, int], ...]] = (
    (100, 10),
    (250, 5),
    (None, 1),
)
DAILY_BASE_XP_CAP: Final[int] = 200       # günlük taban XP tavanı
TARGET_BONUS_XP: Final[int] = 15          # günlük hedef bonusu

# ─── XP: kitap ve quiz ─────────────────────────────────────────────
BOOK_COMPLETION_PERCENT: Final[int] = 20  # kitap sayfasının %20'si
MAX_BOOK_COMPLETION_XP: Final[int] = 200  # kitap başına bitirme bonusu tavanı
QUIZ_XP_PER_CORRECT: Final[int] = 5       # doğru cevap başına XP

# ─── Streak ve freeze ──────────────────────────────────────────────
MIN_PAGES_FOR_STREAK: Final[int] = 10     # günün "nitelikli" sayılması için asgari sayfa
# (en az streak uzunluğu, yüzde bonus) — büyükten küçüğe sıralı
STREAK_TIERS: Final[tuple[tuple[int, int], ...]] = ((30, 25), (14, 15), (7, 10))
FREEZE_CREDITS_PER_WEEK: Final[int] = 1   # her Pazartesi setlenir, birikmez
NIGHT_OWL_CUTOFF_HOUR: Final[int] = 3     # 00:00-02:59 okumaları bir önceki güne yazılır

# ─── Seviye ────────────────────────────────────────────────────────
# Threshold(L) = LEVEL_XP_BASE * (L - 1)^2
LEVEL_XP_BASE: Final[int] = 100

# ─── Rozet (Badge) eşikleri ────────────────────────────────────────
BADGE_FIRST_STEP_BOOKS: Final[int] = 1
BADGE_BOOK_COLLECTOR_BOOKS: Final[int] = 5
BADGE_ON_FIRE_STREAK: Final[int] = 7
BADGE_STREAK_MASTER_STREAK: Final[int] = 30
BADGE_BOOKWORM_PAGES: Final[int] = 1_000
BADGE_MARATHON_READER_PAGES: Final[int] = 5_000
BADGE_RISING_STAR_LEVEL: Final[int] = 5
BADGE_LITERARY_SAGE_LEVEL: Final[int] = 10

# ─── Kullanıcı varsayılanları ve API sınırları ─────────────────────
DEFAULT_TIMEZONE: Final[str] = "Europe/Istanbul"
DEFAULT_DAILY_TARGET_PAGES: Final[int] = 20
MAX_PAGES_PER_REQUEST: Final[int] = 1000  # tek okuma isteğinde kabul edilen en fazla sayfa
