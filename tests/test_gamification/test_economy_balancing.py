"""
Oyun Ekonomisi Dengeleme (Balancing) ve Uçtan Uca Simülasyon Testleri (Hafta 7).

`config/gamification.yaml` üzerinden yüklenen katsayıların 30/60/90 günlük
kullanıcı ilerlemesini, suistimal (spam) tavanlarını ve rozet ulaşılabilirliğini
dengeli tuttuğunu doğrular.
"""
from app.core.gamification import (
    BadgeMetrics,
    calculate_reading_xp,
    constants,
    evaluate_badges,
)
from app.core.gamification.simulator import (
    CASUAL_READER,
    HARDCORE_READER,
    REGULAR_READER,
    compare_personas,
    simulate_user,
)


class TestEconomyProgressionBalance:
    def test_persona_hierarchy_holds_at_90_days(self):
        results = compare_personas(days=90, seed=42)
        casual = results[CASUAL_READER.name]
        regular = results[REGULAR_READER.name]
        hardcore = results[HARDCORE_READER.name]

        assert casual.total_pages_read < regular.total_pages_read < hardcore.total_pages_read
        assert casual.total_xp_earned < regular.total_xp_earned < hardcore.total_xp_earned
        assert casual.final_level < regular.final_level < hardcore.final_level
        assert casual.books_completed < regular.books_completed < hardcore.books_completed

    def test_levels_stay_within_healthy_90_day_bands(self):
        results = compare_personas(days=90, seed=42)
        assert 3 <= results[CASUAL_READER.name].final_level <= 5
        assert 6 <= results[REGULAR_READER.name].final_level <= 8
        assert 8 <= results[HARDCORE_READER.name].final_level <= 11

    def test_anti_exploit_daily_cap_and_split_invariance(self):
        extreme = calculate_reading_xp(pages_read=10_000, daily_target=20, streak_before=30)
        assert extreme["base_xp"] == constants.DAILY_BASE_XP_CAP
        assert extreme["target_bonus_xp"] == constants.TARGET_BONUS_XP

        single = calculate_reading_xp(pages_read=120, daily_target=20, streak_before=14)
        total_split_xp = 0
        already = 0
        for chunk in (15, 25, 40, 40):
            part = calculate_reading_xp(
                pages_read=chunk,
                daily_target=20,
                already_read_today=already,
                streak_before=14,
            )
            total_split_xp += part["reading_total_xp"]
            already += chunk
        assert total_split_xp == single["reading_total_xp"]


class TestEndToEndBadgesAndSensitivity:
    def test_badge_unlock_distribution_across_personas_at_90_days(self):
        results = compare_personas(days=90, seed=42)

        def earned_codes(res):
            metrics = BadgeMetrics(
                books_completed=res.books_completed,
                current_streak=res.final_streak,
                longest_streak=res.longest_streak,
                total_pages_read=res.total_pages_read,
                current_level=res.final_level,
            )
            return evaluate_badges(metrics).all_earned_codes

        casual_badges = earned_codes(results[CASUAL_READER.name])
        regular_badges = earned_codes(results[REGULAR_READER.name])
        hardcore_badges = earned_codes(results[HARDCORE_READER.name])

        assert "first_step" in casual_badges
        assert "literary_sage" not in casual_badges
        assert {"first_step", "book_collector", "on_fire", "bookworm", "rising_star"}.issubset(
            regular_badges
        )
        assert {
            "first_step",
            "book_collector",
            "on_fire",
            "streak_master",
            "bookworm",
            "rising_star",
        }.issubset(hardcore_badges)
        assert len(casual_badges) < len(regular_badges) <= len(hardcore_badges)

    def test_lowering_streak_threshold_improves_casual_retention(self):
        default_run = simulate_user(CASUAL_READER, days=90, seed=42, min_pages_for_streak=10)
        relaxed_run = simulate_user(CASUAL_READER, days=90, seed=42, min_pages_for_streak=5)
        assert relaxed_run.longest_streak > default_run.longest_streak
        assert (
            relaxed_run.daily_logs[-1].cumulative_qualified_days
            > default_run.daily_logs[-1].cumulative_qualified_days
        )
