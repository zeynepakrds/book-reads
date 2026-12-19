"""
Rozet (Badge) değerlendirme motoru birim ve sınır değer testleri.
"""
import pytest

from app.core.gamification import (
    BADGE_CATALOG,
    BadgeCategory,
    BadgeDefinition,
    BadgeMetrics,
    calculate_badge_progress,
    evaluate_badges,
    get_badge_by_code,
)


class TestBadgeCatalog:
    def test_catalog_contains_required_roadmap_badges(self):
        codes = {badge.code for badge in BADGE_CATALOG}
        assert {"first_step", "on_fire", "bookworm"}.issubset(codes)

    def test_catalog_codes_are_unique_and_thresholds_positive(self):
        codes = [badge.code for badge in BADGE_CATALOG]
        assert len(codes) == len(set(codes))
        assert all(badge.threshold > 0 for badge in BADGE_CATALOG)

    def test_get_badge_by_code_found_and_missing(self):
        first = get_badge_by_code("first_step")
        assert first is not None
        assert first.title == "İlk Adım"
        assert first.threshold == 1
        assert get_badge_by_code("unknown_badge_code") is None


class TestBadgeValidation:
    @pytest.mark.parametrize("bad_code", ["", "   "])
    def test_badge_definition_rejects_empty_code(self, bad_code):
        with pytest.raises(ValueError, match="boş"):
            BadgeDefinition(
                code=bad_code,
                title="Test",
                description="Test",
                category=BadgeCategory.BOOK,
                threshold=1,
            )

    @pytest.mark.parametrize("bad_threshold", [0, -1, -100])
    def test_badge_definition_rejects_non_positive_threshold(self, bad_threshold):
        with pytest.raises(ValueError, match="pozitif"):
            BadgeDefinition(
                code="bad",
                title="Test",
                description="Test",
                category=BadgeCategory.BOOK,
                threshold=bad_threshold,
            )

    def test_metrics_reject_invalid_values(self):
        with pytest.raises(ValueError, match="kitap"):
            BadgeMetrics(books_completed=-1)
        with pytest.raises(ValueError, match="Streak"):
            BadgeMetrics(current_streak=-1)
        with pytest.raises(ValueError, match="Streak"):
            BadgeMetrics(longest_streak=-2)
        with pytest.raises(ValueError, match="sayfa"):
            BadgeMetrics(total_pages_read=-10)
        with pytest.raises(ValueError, match="Seviye"):
            BadgeMetrics(current_level=0)

    def test_evaluate_rejects_blank_already_earned_code(self):
        with pytest.raises(ValueError, match="boş"):
            evaluate_badges(BadgeMetrics(), already_earned=["first_step", "  "])

    def test_evaluate_rejects_duplicate_codes_in_custom_catalog(self):
        dup = (
            BadgeDefinition("dup", "A", "Desc", BadgeCategory.BOOK, 1),
            BadgeDefinition("dup", "B", "Desc", BadgeCategory.PAGES, 100),
        )
        with pytest.raises(ValueError, match="yinelenen"):
            evaluate_badges(BadgeMetrics(), catalog=dup)


class TestBadgeThresholds:
    def test_fresh_user_earns_nothing(self):
        result = evaluate_badges(BadgeMetrics())
        assert result.newly_earned == ()
        assert result.all_earned_codes == frozenset()
        assert len(result.progress) == len(BADGE_CATALOG)

    @pytest.mark.parametrize(
        ("code", "below", "at_threshold"),
        [
            ("first_step", BadgeMetrics(books_completed=0), BadgeMetrics(books_completed=1)),
            ("book_collector", BadgeMetrics(books_completed=4), BadgeMetrics(books_completed=5)),
            ("on_fire", BadgeMetrics(current_streak=6), BadgeMetrics(current_streak=7)),
            ("streak_master", BadgeMetrics(longest_streak=29), BadgeMetrics(longest_streak=30)),
            ("bookworm", BadgeMetrics(total_pages_read=999), BadgeMetrics(total_pages_read=1000)),
            (
                "marathon_reader",
                BadgeMetrics(total_pages_read=4999),
                BadgeMetrics(total_pages_read=5000),
            ),
            ("rising_star", BadgeMetrics(current_level=4), BadgeMetrics(current_level=5)),
            ("literary_sage", BadgeMetrics(current_level=9), BadgeMetrics(current_level=10)),
        ],
    )
    def test_exact_boundary_for_each_catalog_badge(self, code, below, at_threshold):
        before = evaluate_badges(below)
        after = evaluate_badges(at_threshold)
        assert code not in before.all_earned_codes
        assert code in after.all_earned_codes
        assert any(b.code == code for b in after.newly_earned)

    def test_longest_streak_counts_even_when_current_streak_is_zero(self):
        result = evaluate_badges(BadgeMetrics(current_streak=0, longest_streak=7))
        assert [b.code for b in result.newly_earned] == ["on_fire"]

    def test_multiple_badges_can_unlock_in_one_evaluation(self):
        metrics = BadgeMetrics(
            books_completed=5,
            current_streak=30,
            longest_streak=30,
            total_pages_read=5_000,
            current_level=10,
        )
        result = evaluate_badges(metrics)
        assert len(result.newly_earned) == len(BADGE_CATALOG)
        assert result.all_earned_codes == frozenset(b.code for b in BADGE_CATALOG)


class TestBadgeIdempotencyAndProgress:
    def test_already_earned_badges_are_not_re_awarded(self):
        metrics = BadgeMetrics(books_completed=1, current_streak=7, total_pages_read=1000)
        first = evaluate_badges(metrics)
        second = evaluate_badges(metrics, already_earned=first.all_earned_codes)
        assert len(first.newly_earned) == 3
        assert second.newly_earned == ()
        assert second.all_earned_codes == first.all_earned_codes

    def test_earned_badge_is_never_revoked_even_if_metric_drops(self):
        # Kullanıcının streak'i sonradan sıfırlansa bile kazanılmış "on_fire" rozeti kalır.
        result = evaluate_badges(
            BadgeMetrics(current_streak=0, longest_streak=0),
            already_earned=["on_fire"],
        )
        assert result.newly_earned == ()
        assert "on_fire" in result.all_earned_codes
        on_fire_progress = next(p for p in result.progress if p.badge.code == "on_fire")
        assert on_fire_progress.earned is True
        assert on_fire_progress.progress_pct == 100.0

    def test_progress_percentage_floors_to_two_decimals_below_100(self):
        bookworm = get_badge_by_code("bookworm")
        assert bookworm is not None
        # 999 / 1000 = 99.90%
        prog = calculate_badge_progress(bookworm, BadgeMetrics(total_pages_read=999))
        assert prog.earned is False
        assert prog.current_value == 999
        assert prog.target_value == 1000
        assert prog.progress_pct == 99.9

        # 1 / 3 = 33.33% (aşağı yuvarlama)
        custom = BadgeDefinition("tri", "Üç", "3 kitap", BadgeCategory.BOOK, 3)
        third = calculate_badge_progress(custom, BadgeMetrics(books_completed=1))
        assert third.progress_pct == 33.33
        assert third.earned is False

    def test_progress_caps_at_100_when_exceeding_threshold(self):
        bookworm = get_badge_by_code("bookworm")
        assert bookworm is not None
        prog = calculate_badge_progress(bookworm, BadgeMetrics(total_pages_read=2500))
        assert prog.earned is True
        assert prog.progress_pct == 100.0
