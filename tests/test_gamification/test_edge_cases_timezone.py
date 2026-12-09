"""
Hafta 4 — Uç Durum Matrisi: Zaman, saat dilimi ve yaz saati (DST)
`compute_effective_date` için uç durumlar. Beklenen değerler IANA saat dilimi kurallarından
elle hesaplanmıştır (her testte yerel saat yorum olarak yazılıdır).
Matris belgesi: docs/05_edge_case_matrix.md
"""
from datetime import date, datetime, timezone

import pytest

from app.core.gamification.streak_engine import compute_effective_date


def _utc(text):
    return datetime.fromisoformat(text).replace(tzinfo=timezone.utc)


class TestDaylightSavingTime:
    BERLIN = "Europe/Berlin"
    NEW_YORK = "America/New_York"
    ISTANBUL = "Europe/Istanbul"

    def test_berlin_spring_forward(self):
        """2026-03-29: 02:00 CET -> 03:00 CEST (01:00 UTC)."""
        assert compute_effective_date(_utc("2026-03-29T00:59:00"), self.BERLIN) == date(2026, 3, 28)  # 01:59 CET
        assert compute_effective_date(_utc("2026-03-29T01:00:00"), self.BERLIN) == date(2026, 3, 29)  # 03:00 CEST

    def test_berlin_fall_back_repeats_the_02_hour_but_stays_on_the_same_day(self):
        """2026-10-25: 03:00 CEST -> 02:00 CET (01:00 UTC); 02:xx yerel saat iki kez yaşanır."""
        assert compute_effective_date(_utc("2026-10-25T00:59:00"), self.BERLIN) == date(2026, 10, 24)  # 02:59 CEST
        assert compute_effective_date(_utc("2026-10-25T01:00:00"), self.BERLIN) == date(2026, 10, 24)  # 02:00 CET
        assert compute_effective_date(_utc("2026-10-25T01:59:00"), self.BERLIN) == date(2026, 10, 24)  # 02:59 CET
        assert compute_effective_date(_utc("2026-10-25T02:00:00"), self.BERLIN) == date(2026, 10, 25)  # 03:00 CET

    def test_new_york_spring_forward_and_fall_back(self):
        assert compute_effective_date(_utc("2026-03-08T06:59:00"), self.NEW_YORK) == date(2026, 3, 7)  # 01:59 EST
        assert compute_effective_date(_utc("2026-03-08T07:00:00"), self.NEW_YORK) == date(2026, 3, 8)  # 03:00 EDT
        assert compute_effective_date(_utc("2026-11-01T07:00:00"), self.NEW_YORK) == date(2026, 10, 31)  # 02:00 EST
        assert compute_effective_date(_utc("2026-11-01T08:00:00"), self.NEW_YORK) == date(2026, 11, 1)  # 03:00 EST

    def test_istanbul_has_no_daylight_saving_time(self):
        """Türkiye 2016'dan beri kalıcı UTC+3; Avrupa yaz saati günlerinde bile kayma olmaz."""
        assert compute_effective_date(_utc("2026-03-28T23:59:00"), self.ISTANBUL) == date(2026, 3, 28)  # 02:59
        assert compute_effective_date(_utc("2026-03-29T00:00:00"), self.ISTANBUL) == date(2026, 3, 29)  # 03:00
        assert compute_effective_date(_utc("2026-10-24T23:59:00"), self.ISTANBUL) == date(2026, 10, 24)  # 02:59
        assert compute_effective_date(_utc("2026-10-25T00:00:00"), self.ISTANBUL) == date(2026, 10, 25)  # 03:00

    def test_effective_date_never_goes_backward_during_fall_back(self):
        last = None
        for hour in range(0, 4):
            for minute in (0, 30):
                instant = _utc(f"2026-10-25T{hour:02d}:{minute:02d}:00")
                current = compute_effective_date(instant, self.BERLIN, last)
                assert last is None or current >= last
                last = current


class TestUnusualUtcOffsets:
    def test_half_hour_offset_india(self):
        """Asia/Kolkata UTC+5:30: yerel 03:00 = 21:30 UTC."""
        assert compute_effective_date(_utc("2026-11-20T21:29:00"), "Asia/Kolkata") == date(2026, 11, 20)
        assert compute_effective_date(_utc("2026-11-20T21:30:00"), "Asia/Kolkata") == date(2026, 11, 21)

    def test_quarter_hour_offset_nepal(self):
        """Asia/Kathmandu UTC+5:45: yerel 03:00 = 21:15 UTC."""
        assert compute_effective_date(_utc("2026-11-20T21:14:00"), "Asia/Kathmandu") == date(2026, 11, 20)
        assert compute_effective_date(_utc("2026-11-20T21:15:00"), "Asia/Kathmandu") == date(2026, 11, 21)

    def test_same_instant_spans_two_days_between_the_extreme_zones(self):
        instant = _utc("2026-11-20T13:00:00")
        assert compute_effective_date(instant, "Pacific/Kiritimati") == date(2026, 11, 21)   # 03:00, UTC+14
        assert compute_effective_date(instant, "Pacific/Pago_Pago") == date(2026, 11, 19)    # 02:00, UTC-11


class TestPrecisionAndValidation:
    ISTANBUL = "Europe/Istanbul"

    def test_microsecond_before_and_at_the_cutoff(self):
        before = datetime(2026, 11, 20, 23, 59, 59, 999_999, tzinfo=timezone.utc)   # 02:59:59.999999 İstanbul
        at = datetime(2026, 11, 21, 0, 0, 0, 0, tzinfo=timezone.utc)                # 03:00:00 İstanbul
        assert compute_effective_date(before, self.ISTANBUL) == date(2026, 11, 20)
        assert compute_effective_date(at, self.ISTANBUL) == date(2026, 11, 21)

    @pytest.mark.parametrize("cutoff", [-1, 24, 100])
    def test_cutoff_hour_outside_0_23_raises(self, cutoff):
        with pytest.raises(ValueError, match="cutoff_hour"):
            compute_effective_date(_utc("2026-11-20T12:00:00"), self.ISTANBUL, cutoff_hour=cutoff)

    def test_cutoff_hour_bounds_are_accepted(self):
        noon = _utc("2026-11-20T09:00:00")   # 12:00 İstanbul
        assert compute_effective_date(noon, self.ISTANBUL, cutoff_hour=0) == date(2026, 11, 20)
        assert compute_effective_date(noon, self.ISTANBUL, cutoff_hour=23) == date(2026, 11, 19)

    def test_changing_timezone_cannot_win_the_same_day_twice(self):
        """İstanbul'da 21 Kasım 04:00'te okuyan kullanıcı New York'a geçerek 20 Kasım'ı yeniden kazanamaz."""
        instant = _utc("2026-11-21T01:00:00")                                    # 04:00 İstanbul
        in_istanbul = compute_effective_date(instant, self.ISTANBUL)
        in_new_york = compute_effective_date(instant, "America/New_York", last_effective_date=in_istanbul)
        assert in_istanbul == date(2026, 11, 21)
        assert compute_effective_date(instant, "America/New_York") == date(2026, 11, 20)   # 20:00 New York
        assert in_new_york == date(2026, 11, 21)

    def test_unknown_timezone_name_raises(self):
        with pytest.raises(ValueError, match="Geçersiz saat dilimi"):
            compute_effective_date(_utc("2026-11-20T12:00:00"), "Not/AZone")
