"""
YAML konfigürasyon yükleyicisi (`config/gamification.yaml`) birim ve doğrulama testleri.
"""
import pytest

from app.core.gamification import (
    DEFAULT_CONFIG_PATH,
    GamificationConfig,
    constants,
    load_gamification_config,
)
from app.core.gamification.config_loader import _parse_scalar, _strip_comment


class TestDefaultConfigLoading:
    def test_default_yaml_exists_and_loads_valid_config(self):
        assert DEFAULT_CONFIG_PATH.is_file()
        cfg = load_gamification_config()
        assert isinstance(cfg, GamificationConfig)
        assert cfg.xp_scale == 10
        assert cfg.xp_tiers == ((100, 10), (250, 5), (None, 1))
        assert cfg.daily_base_xp_cap == 200
        assert cfg.target_bonus_xp == 15
        assert cfg.streak_tiers == ((30, 25), (14, 15), (7, 10))
        assert cfg.min_pages_for_streak == 10
        assert cfg.freeze_credits_per_week == 1
        assert cfg.night_owl_cutoff_hour == 3
        assert cfg.level_xp_base == 100
        assert cfg.badge_first_step_books == 1
        assert cfg.badge_bookworm_pages == 1000
        assert cfg.default_timezone == "Europe/Istanbul"

    def test_constants_module_matches_loaded_yaml(self):
        cfg = load_gamification_config()
        assert constants.XP_SCALE == cfg.xp_scale
        assert constants.XP_TIERS == cfg.xp_tiers
        assert constants.DAILY_BASE_XP_CAP == cfg.daily_base_xp_cap
        assert constants.TARGET_BONUS_XP == cfg.target_bonus_xp
        assert constants.BOOK_COMPLETION_PERCENT == cfg.book_completion_percent
        assert constants.MAX_BOOK_COMPLETION_XP == cfg.max_book_completion_xp
        assert constants.QUIZ_XP_PER_CORRECT == cfg.quiz_xp_per_correct
        assert constants.MIN_PAGES_FOR_STREAK == cfg.min_pages_for_streak
        assert constants.STREAK_TIERS == cfg.streak_tiers
        assert constants.FREEZE_CREDITS_PER_WEEK == cfg.freeze_credits_per_week
        assert constants.NIGHT_OWL_CUTOFF_HOUR == cfg.night_owl_cutoff_hour
        assert constants.LEVEL_XP_BASE == cfg.level_xp_base
        assert constants.BADGE_FIRST_STEP_BOOKS == cfg.badge_first_step_books
        assert constants.BADGE_BOOK_COLLECTOR_BOOKS == cfg.badge_book_collector_books
        assert constants.BADGE_ON_FIRE_STREAK == cfg.badge_on_fire_streak
        assert constants.BADGE_STREAK_MASTER_STREAK == cfg.badge_streak_master_streak
        assert constants.BADGE_BOOKWORM_PAGES == cfg.badge_bookworm_pages
        assert constants.BADGE_MARATHON_READER_PAGES == cfg.badge_marathon_reader_pages
        assert constants.BADGE_RISING_STAR_LEVEL == cfg.badge_rising_star_level
        assert constants.BADGE_LITERARY_SAGE_LEVEL == cfg.badge_literary_sage_level
        assert constants.DEFAULT_TIMEZONE == cfg.default_timezone
        assert constants.DEFAULT_DAILY_TARGET_PAGES == cfg.default_daily_target_pages
        assert constants.MAX_PAGES_PER_REQUEST == cfg.max_pages_per_request


class TestYamlParserHelpers:
    def test_strip_comment_preserves_hash_inside_quotes(self):
        assert _strip_comment('key: "a#b" # trailing') == 'key: "a#b"'
        assert _strip_comment("key: 10") == "key: 10"

    def test_parse_scalar_handles_null_int_quoted_and_plain_text(self):
        assert _parse_scalar("null") is None
        assert _parse_scalar("42") == 42
        assert _parse_scalar('"Europe/Istanbul"') == "Europe/Istanbul"
        assert _parse_scalar("plain_value") == "plain_value"


class TestConfigValidationErrors:
    def test_missing_file_raises_file_not_found(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_gamification_config(tmp_path / "missing.yaml")

    @pytest.mark.parametrize(
        ("bad_yaml", "match"),
        [
            ("  orphan_key: 1\n", "bölüm tanımlı değil"),
            ("xp:\n  - 100:10\n", "liste anahtarı yok"),
            ("xp:\n  not_a_key_value\n", "':' bekleniyordu"),
            ("xp:\n  scale: 10\n", "bölümü eksik"),
        ],
    )
    def test_malformed_yaml_raises_value_error(self, tmp_path, bad_yaml, match):
        cfg_file = tmp_path / "bad.yaml"
        cfg_file.write_text(bad_yaml, encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            load_gamification_config(cfg_file)

    def _base_yaml(self) -> str:
        return DEFAULT_CONFIG_PATH.read_text(encoding="utf-8")

    def test_missing_key_raises_value_error(self, tmp_path):
        text = self._base_yaml().replace("  daily_base_xp_cap: 200\n", "")
        p = tmp_path / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="anahtarı eksik"):
            load_gamification_config(p)

    def test_non_integer_value_raises_value_error(self, tmp_path):
        text = self._base_yaml().replace("  scale: 10", '  scale: "ten"')
        p = tmp_path / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="Tam sayı"):
            load_gamification_config(p)

    def test_out_of_range_integer_raises_value_error(self, tmp_path):
        text = self._base_yaml().replace("  daily_base_xp_cap: 200", "  daily_base_xp_cap: 0")
        p = tmp_path / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="en az 1"):
            load_gamification_config(p)

    def test_cutoff_hour_above_23_raises_value_error(self, tmp_path):
        text = self._base_yaml().replace("  night_owl_cutoff_hour: 3", "  night_owl_cutoff_hour: 24")
        p = tmp_path / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="0 ile 23"):
            load_gamification_config(p)

    def test_empty_timezone_raises_value_error(self, tmp_path):
        text = self._base_yaml().replace('timezone: "Europe/Istanbul"', 'timezone: "  "')
        p = tmp_path / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match="timezone"):
            load_gamification_config(p)

    def test_empty_xp_tiers_raises_value_error(self, tmp_path):
        lines = [
            line for line in self._base_yaml().splitlines()
            if not line.lstrip().startswith('- "100:10"')
            and not line.lstrip().startswith('- "250:5"')
            and not line.lstrip().startswith('- "null:1"')
        ]
        p = tmp_path / "cfg.yaml"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match="xp.tiers"):
            load_gamification_config(p)

    def test_empty_streak_tiers_raises_value_error(self, tmp_path):
        lines = [
            line for line in self._base_yaml().splitlines()
            if not line.lstrip().startswith('- "30:25"')
            and not line.lstrip().startswith('- "14:15"')
            and not line.lstrip().startswith('- "7:10"')
        ]
        p = tmp_path / "cfg.yaml"
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        with pytest.raises(ValueError, match="streak.tiers"):
            load_gamification_config(p)

    @pytest.mark.parametrize(
        ("old", "new", "match"),
        [
            ('    - "100:10"', '    - "100"', "Geçersiz XP kademesi"),
            ('    - "100:10"', '    - "0:10"', "XP kademesi pozitif"),
            ('    - "30:25"', '    - "30"', "Geçersiz streak kademesi"),
            ('    - "30:25"', '    - "30:0"', "Streak kademesi pozitif"),
        ],
    )
    def test_invalid_tiers_raise_value_error(self, tmp_path, old, new, match):
        text = self._base_yaml().replace(old, new)
        p = tmp_path / "cfg.yaml"
        p.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=match):
            load_gamification_config(p)
