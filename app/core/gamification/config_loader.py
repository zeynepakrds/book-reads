"""
BookReads Gamification — YAML Konfigürasyon Yükleyicisi (saf Python)

Oyun ekonomisi parametrelerini `config/gamification.yaml` dosyasından okur ve
doğrulanmış, değişmez (`frozen`) bir `GamificationConfig` nesnesine dönüştürür.

Tasarım ilkesi:
  * Çekirdek modül saflığını (`TestDomainPurity`) korumak için üçüncü parti
    YAML kütüphanesi (PyYAML vb.) gerektirmez; standart YAML 1.2'nin iki düzeyli
    eşleme + liste alt kümesini yalnızca Python standart kütüphanesiyle ayrıştırır.

Sorumlu: Matematik Ekibi
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_CONFIG_PATH: Path = (
    Path(__file__).resolve().parents[3] / "config" / "gamification.yaml"
)


@dataclass(frozen=True)
class GamificationConfig:
    """Doğrulanmış oyun ekonomisi konfigürasyon modeli."""

    xp_scale: int
    xp_tiers: tuple[tuple[int | None, int], ...]
    daily_base_xp_cap: int
    target_bonus_xp: int
    book_completion_percent: int
    max_book_completion_xp: int
    quiz_xp_per_correct: int

    min_pages_for_streak: int
    streak_tiers: tuple[tuple[int, int], ...]
    freeze_credits_per_week: int
    night_owl_cutoff_hour: int

    level_xp_base: int

    badge_first_step_books: int
    badge_book_collector_books: int
    badge_on_fire_streak: int
    badge_streak_master_streak: int
    badge_bookworm_pages: int
    badge_marathon_reader_pages: int
    badge_rising_star_level: int
    badge_literary_sage_level: int

    default_timezone: str
    default_daily_target_pages: int
    max_pages_per_request: int


def _strip_comment(line: str) -> str:
    """Tırnak dışındaki `#` yorumlarını satırdan temizler."""
    in_quotes = False
    for idx, ch in enumerate(line):
        if ch == '"':
            in_quotes = not in_quotes
        elif ch == "#" and not in_quotes:
            return line[:idx].rstrip()
    return line.rstrip()


def _parse_scalar(raw: str) -> Any:
    """Basit YAML skaler değerini (str, int, None) Python nesnesine çevirir."""
    value = raw.strip()
    if value == "null":
        return None
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        return value[1:-1]
    try:
        return int(value)
    except ValueError:
        return value


def _apply_yaml_line(
    data: dict[str, dict[str, Any]],
    section: str | None,
    active_list_key: str | None,
    cleaned: str,
    line_no: int,
) -> tuple[str | None, str | None]:
    """Tek bir yorumsuz, boş olmayan YAML satırını işler."""
    indent = len(cleaned) - len(cleaned.lstrip(" "))
    stripped = cleaned.strip()

    if indent == 0 and stripped.endswith(":"):
        new_section = stripped[:-1].strip()
        data[new_section] = {}
        return new_section, None
    if section is None:
        raise ValueError(f"YAML sözdizimi hatası (satır {line_no}): bölüm tanımlı değil.")
    if stripped.startswith("- "):
        if active_list_key is None:
            raise ValueError(f"YAML sözdizimi hatası (satır {line_no}): liste anahtarı yok.")
        data[section][active_list_key].append(_parse_scalar(stripped[2:]))
        return section, active_list_key
    if ":" not in stripped:
        raise ValueError(f"YAML sözdizimi hatası (satır {line_no}): ':' bekleniyordu.")
    key, _, val = stripped.partition(":")
    key, val = key.strip(), val.strip()
    if not val:
        data[section][key] = []
        return section, key
    data[section][key] = _parse_scalar(val)
    return section, None


def _parse_simple_yaml(text: str) -> dict[str, dict[str, Any]]:
    """İki düzeyli `section -> key: value | list[str]` YAML metnini ayrıştırır."""
    data: dict[str, dict[str, Any]] = {}
    section: str | None = None
    active_list_key: str | None = None

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        cleaned = _strip_comment(raw_line)
        if not cleaned.strip():
            continue
        section, active_list_key = _apply_yaml_line(
            data, section, active_list_key, cleaned, line_no,
        )
    return data


def _require_section(data: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    """Zorunlu bir üst YAML bölümünü döndürür."""
    if name not in data:
        raise ValueError(f"Konfigürasyon bölümü eksik: {name!r}")
    return data[name]


def _require_int(section: dict[str, Any], key: str, minimum: int = 0) -> int:
    """Bir bölümdeki tam sayı alanı okur ve alt sınırını doğrular."""
    if key not in section:
        raise ValueError(f"Konfigürasyon anahtarı eksik: {key!r}")
    value = section[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"Tam sayı bekleniyordu: {key!r}")
    if value < minimum:
        raise ValueError(f"{key!r} en az {minimum} olmalıdır (gelen: {value}).")
    return value


def _parse_single_xp_tier(entry: Any) -> tuple[int | None, int]:
    """Tek bir `son_sayfa:oran` XP kademesini ayrıştırır."""
    upper_raw, sep, rate_raw = str(entry).partition(":")
    if not sep:
        raise ValueError(f"Geçersiz XP kademesi: {entry!r}")
    upper = None if upper_raw.strip() == "null" else int(upper_raw.strip())
    rate = int(rate_raw.strip())
    if rate <= 0 or (upper is not None and upper <= 0):
        raise ValueError(f"XP kademesi pozitif olmalıdır: {entry!r}")
    return upper, rate


def _parse_xp_tiers(raw_tiers: Any) -> tuple[tuple[int | None, int], ...]:
    """`["100:10", "250:5", "null:1"]` biçimindeki XP kademelerini ayrıştırır."""
    if not isinstance(raw_tiers, list) or not raw_tiers:
        raise ValueError("xp.tiers boş olmayan bir liste olmalıdır.")
    return tuple(_parse_single_xp_tier(entry) for entry in raw_tiers)


def _parse_streak_tiers(raw_tiers: Any) -> tuple[tuple[int, int], ...]:
    """`["30:25", "14:15", "7:10"]` biçimindeki streak kademelerini ayrıştırır."""
    if not isinstance(raw_tiers, list) or not raw_tiers:
        raise ValueError("streak.tiers boş olmayan bir liste olmalıdır.")
    result: list[tuple[int, int]] = []
    for entry in raw_tiers:
        days_raw, sep, pct_raw = str(entry).partition(":")
        if not sep:
            raise ValueError(f"Geçersiz streak kademesi: {entry!r}")
        min_days = int(days_raw.strip())
        pct = int(pct_raw.strip())
        if min_days <= 0 or pct <= 0:
            raise ValueError(f"Streak kademesi pozitif olmalıdır: {entry!r}")
        result.append((min_days, pct))
    return tuple(result)


def load_gamification_config(
    path: Path | str = DEFAULT_CONFIG_PATH,
) -> GamificationConfig:
    """
    Verilen YAML dosyasından oyunlaştırma konfigürasyonunu yükler ve doğrular.

    Args:
        path: Konfigürasyon YAML dosyasının yolu (varsayılan: `config/gamification.yaml`).

    Returns:
        Doğrulanmış `GamificationConfig` nesnesi.

    Raises:
        FileNotFoundError: Dosya mevcut değilse.
        ValueError: YAML biçimi bozuksa, zorunlu anahtar eksikse veya sınır dışı değer varsa.
    """
    config_path = Path(path)
    data = _parse_simple_yaml(config_path.read_text(encoding="utf-8"))

    xp = _require_section(data, "xp")
    streak = _require_section(data, "streak")
    level = _require_section(data, "level")
    badges = _require_section(data, "badges")
    defaults = _require_section(data, "defaults")

    cutoff = _require_int(streak, "night_owl_cutoff_hour", minimum=0)
    if cutoff > 23:
        raise ValueError("night_owl_cutoff_hour 0 ile 23 arasında olmalıdır.")

    tz_name = defaults.get("timezone")
    if not isinstance(tz_name, str) or not tz_name.strip():
        raise ValueError("defaults.timezone boş olmayan bir metin olmalıdır.")

    return GamificationConfig(
        xp_scale=_require_int(xp, "scale", minimum=1),
        xp_tiers=_parse_xp_tiers(xp.get("tiers")),
        daily_base_xp_cap=_require_int(xp, "daily_base_xp_cap", minimum=1),
        target_bonus_xp=_require_int(xp, "target_bonus_xp", minimum=0),
        book_completion_percent=_require_int(xp, "book_completion_percent", minimum=0),
        max_book_completion_xp=_require_int(xp, "max_book_completion_xp", minimum=0),
        quiz_xp_per_correct=_require_int(xp, "quiz_xp_per_correct", minimum=0),
        min_pages_for_streak=_require_int(streak, "min_pages_for_streak", minimum=1),
        streak_tiers=_parse_streak_tiers(streak.get("tiers")),
        freeze_credits_per_week=_require_int(streak, "freeze_credits_per_week", minimum=0),
        night_owl_cutoff_hour=cutoff,
        level_xp_base=_require_int(level, "xp_base", minimum=1),
        badge_first_step_books=_require_int(badges, "first_step_books", minimum=1),
        badge_book_collector_books=_require_int(badges, "book_collector_books", minimum=1),
        badge_on_fire_streak=_require_int(badges, "on_fire_streak", minimum=1),
        badge_streak_master_streak=_require_int(badges, "streak_master_streak", minimum=1),
        badge_bookworm_pages=_require_int(badges, "bookworm_pages", minimum=1),
        badge_marathon_reader_pages=_require_int(badges, "marathon_reader_pages", minimum=1),
        badge_rising_star_level=_require_int(badges, "rising_star_level", minimum=1),
        badge_literary_sage_level=_require_int(badges, "literary_sage_level", minimum=1),
        default_timezone=tz_name.strip(),
        default_daily_target_pages=_require_int(defaults, "daily_target_pages", minimum=1),
        max_pages_per_request=_require_int(defaults, "max_pages_per_request", minimum=1),
    )
