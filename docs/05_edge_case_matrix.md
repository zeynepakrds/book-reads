# BookReads Gamification — Uç Durum Matrisi (Edge Case Matrix)

**Sorumlu:** Matematik Ekibi  
**Tarih:** Hafta 4  
**Durum:** İncelemeye Hazır (Taslak)  
**Test dizini:** `tests/test_gamification/`  
**CI:** `.github/workflows/gamification-ci.yml` (pytest + kapsam + ruff)  

---

## 1. Amaç ve Okuma Kılavuzu

Bu belge, oyunlaştırma çekirdeğinin (XP, seviye, streak/freeze, zaman) **uç durumlarını** tek tabloda toplar. Her satır:

* bir **senaryoyu**,
* kuralların öngördüğü **beklenen davranışı**,
* bu davranışı doğrulayan **otomatik testi** (`dosya::sınıf::test`) gösterir.

Belge ile testler birbirine bağlıdır: `test_edge_case_matrix.py`, tablodaki her test referansının gerçekten var olduğunu ve `test_edge_cases_*.py` dosyalarındaki her testin tabloda yer aldığını denetler. Bir test silinir veya yeniden adlandırılırsa CI kırmızıya döner.

Satır kimlikleri: `EC-<kategori>-<sıra>` (XP: XP motoru, LV: seviye, ST: streak/freeze, TZ: zaman ve saat dilimi, SM: simülatör, PK: paket standartları).

## 2. Özet

| Kategori | Satır sayısı |
|---|---:|
| XP motoru (`xp_engine.py`) | 28 |
| Seviye motoru (`level_engine.py`) | 16 |
| Streak ve freeze (`streak_engine.py`) | 35 |
| Zaman, saat dilimi ve yaz saati (`compute_effective_date`) | 24 |
| Simülatör (`simulator.py`) | 17 |
| Paket standartları | 3 |
| **Toplam** | **123** |

Parametrik testler (örn. her seviye eşiği için ayrı durum) tek satırda gösterilir; gerçek test durumu sayısı satır sayısından fazladır.

---

## 3. Matris

### 3.1. XP motoru (`xp_engine.py`)

| ID | Senaryo | Beklenen davranış | Test |
|---|---|---|---|
| EC-XP-01 | 0 sayfa okundu | 0 XP; hedef ve streak bonusu yok | `test_xp_engine.py::TestReadingSession::test_zero_pages_gives_zero` |
| EC-XP-02 | Negatif sayfa | `ValueError` | `test_xp_engine.py::TestDailyBaseXP::test_negative_pages_raises` |
| EC-XP-03 | Bugün önceden okunan sayfa negatif | `ValueError` | `test_edge_cases_xp.py::TestInputValidation::test_negative_already_read_today_raises` |
| EC-XP-04 | Bugünden önceki streak negatif | `ValueError` | `test_edge_cases_xp.py::TestInputValidation::test_negative_streak_before_raises` |
| EC-XP-05 | 100. ve 101. sayfa (%100 → %50 geçişi) | 100 sayfa = 100 XP, 101 sayfa = 100 XP (100,5 aşağı yuvarlanır) | `test_xp_engine.py::TestDailyBaseXP::test_boundaries` |
| EC-XP-06 | 250/251. sayfa ve 500/501. sayfa (tavan) | 250 → 175 XP, 251 → 175 XP, 500 → 200 XP, 501+ → 200 XP | `test_xp_engine.py::TestDailyBaseXP::test_boundaries` |
| EC-XP-07 | Aşırı büyük sayfa sayısı (10⁹) | Taban XP 200'de kalır; taşma veya hata yok | `test_edge_cases_xp.py::TestExtremeValues::test_huge_page_count_is_capped_not_overflowing` |
| EC-XP-08 | Tavana ulaşıldıktan sonra 1 sayfa daha | 0 XP | `test_edge_cases_xp.py::TestExtremeValues::test_one_more_page_after_the_cap_gives_nothing` |
| EC-XP-09 | Tavandan 1 sayfa önce | Son sayfa 1 XP verir (199 → 200) | `test_edge_cases_xp.py::TestExtremeValues::test_page_just_before_the_cap_gives_partial_xp` |
| EC-XP-10 | Sayfalar 1'er 1'er girilir (700 oturum) | Günlük toplam tavanı (200) aşmaz | `test_edge_cases_xp.py::TestExtremeValues::test_one_page_at_a_time_never_exceeds_daily_cap` |
| EC-XP-11 | Günlük hedef sınırı (hedef−1, hedef, hedef+1) | Bonus yalnızca hedefe ulaşınca (+15 XP) | `test_edge_cases_xp.py::TestDailyTargetBoundary::test_target_bonus_exactly_at_threshold` |
| EC-XP-12 | Günlük hedef 0 veya negatif | Bonus hiç verilmez | `test_edge_cases_xp.py::TestDailyTargetBoundary::test_non_positive_target_never_gives_bonus` |
| EC-XP-13 | Günlük hedef 1 sayfa | İlk sayfada +15 XP bonus | `test_edge_cases_xp.py::TestDailyTargetBoundary::test_target_of_one_page` |
| EC-XP-14 | Hedef birkaç oturumda tamamlanır | Bonus yalnızca hedefi geçiren oturumda verilir | `test_edge_cases_xp.py::TestDailyTargetBoundary::test_target_bonus_appears_only_in_the_crossing_session` |
| EC-XP-15 | Hedef daha önce tamamlanmıştı | Bonus ikinci kez verilmez | `test_xp_engine.py::TestReadingSession::test_target_bonus_not_awarded_twice` |
| EC-XP-16 | Çoklu oturum (1×35, 35×1, 10+25, ...) | Günlük toplam XP, oturum bölünmesinden bağımsız | `test_xp_engine.py::TestSessionSplitIndependence::test_sum_of_sessions_equals_single_session` |
| EC-XP-17 | Kademe geçişi tek oturumun ortasında (90 → 110. sayfa) | İlk 10 sayfa %100, sonraki 10 sayfa %50 → 15 XP | `test_xp_engine.py::TestReadingSession::test_tier_crossing_inside_one_session` |
| EC-XP-18 | Günlük tavan oturumlar arasında | Tavan günün toplamına uygulanır | `test_xp_engine.py::TestReadingSession::test_cap_applies_across_sessions` |
| EC-XP-19 | Streak kademe sınırları (6/7, 13/14, 29/30) | %0 → %10 → %15 → %25; bugün de seriye dahil | `test_xp_engine.py::TestStreakBonus::test_tier_boundaries_use_streak_including_today` |
| EC-XP-20 | Bugün eşiğin altında (9 sayfa) veya özel eşik | Bugün nitelikli değilse çarpan artmaz; eşik parametresi iletilir | `test_xp_engine.py::TestStreakBonus::test_today_counts_when_it_qualifies`<br>`test_edge_cases_xp.py::TestStreakBonusThreshold::test_custom_min_pages_changes_when_today_counts`<br>`test_edge_cases_xp.py::TestStreakBonusThreshold::test_calculate_reading_xp_forwards_min_pages` |
| EC-XP-21 | Streak bonusunda küsurat (15 sayfa, %10 = 1,5) | Tam sayı bölmesi: 1 XP (banker's rounding yok) | `test_xp_engine.py::TestStreakBonus::test_integer_floor_not_banker_rounding` |
| EC-XP-22 | Tüm bonusların üst sınırı | Okuma kaynaklı XP günde en fazla 265 | `test_xp_engine.py::TestStreakBonus::test_max_daily_reading_xp_is_bounded` |
| EC-XP-23 | Azalan getiri | Sayfa başına marjinal XP artmaz; tavandan sonra 0 | `test_edge_cases_xp.py::TestDailyBaseMonotonicity::test_marginal_xp_never_increases` |
| EC-XP-24 | Kitap bonusu: 999 / 1.000 / 2.000 sayfa | 199 / 200 / 200 XP (kitap başına tavan 200) | `test_xp_engine.py::TestBookAndQuiz::test_book_completion_cap` |
| EC-XP-25 | Kitap sayfa sayısı 0 veya negatif | `ValueError` | `test_edge_cases_xp.py::TestInputValidation::test_book_with_non_positive_pages_raises` |
| EC-XP-26 | Quiz: doğru sayısı toplam sorudan fazla | `ValueError` | `test_xp_engine.py::TestBookAndQuiz::test_quiz_invalid_inputs` |
| EC-XP-27 | Quiz: 0 soru, 0 doğru | 0 XP, hata yok | `test_edge_cases_xp.py::TestInputValidation::test_quiz_with_no_questions_gives_zero_xp` |
| EC-XP-28 | Quiz: negatif toplam soru | `ValueError` | `test_edge_cases_xp.py::TestInputValidation::test_quiz_negative_total_raises` |

### 3.2. Seviye motoru (`level_engine.py`)

| ID | Senaryo | Beklenen davranış | Test |
|---|---|---|---|
| EC-LV-01 | 0 XP | Level 1, ilerleme %0 | `test_level_engine.py::TestCalculateLevel::test_initial_level` |
| EC-LV-02 | Negatif XP | `ValueError` | `test_level_engine.py::TestCalculateLevel::test_negative_xp_raises` |
| EC-LV-03 | Her seviye eşiğinde eşik−1, eşik, eşik+1 XP (Level 2–200) | Eşikte seviye atlanır, bir önceki XP'de atlanmaz | `test_edge_cases_level.py::TestBoundaryValueAnalysis::test_one_xp_below_exactly_at_and_one_above_every_threshold` |
| EC-LV-04 | Tam eşikte ilerleme yüzdesi | %0,00 | `test_edge_cases_level.py::TestBoundaryValueAnalysis::test_progress_is_zero_exactly_at_threshold` |
| EC-LV-05 | Bir sonraki seviyeye 1 XP kala yüzde (**bulunan hata**) | En fazla %99,99; %100,00 yalnızca seviye atlayınca görünür (eski sürümde 101. seviyeden sonra %100,00 görünüyordu) | `test_edge_cases_level.py::TestBoundaryValueAnalysis::test_progress_just_below_next_level_is_below_100`<br>`test_edge_cases_level.py::TestExtremeValues::test_progress_stays_below_100_up_to_the_database_limit` |
| EC-LV-06 | Tam kare XP değerleri (100·n²) | Kayan nokta hatası yok; seviye tam eşikte atlar | `test_edge_cases_level.py::TestExtremeValues::test_integer_formula_has_no_float_error_on_perfect_squares` |
| EC-LV-07 | 10¹⁵ mertebesinde XP | Tam sayı aritmetiğiyle doğru seviye | `test_edge_cases_level.py::TestExtremeValues::test_very_large_xp_matches_exact_integer_math` |
| EC-LV-08 | PostgreSQL `INTEGER` üst sınırı (2.147.483.647 XP) | Hata yok; ilerleme [0, 100) aralığında | `test_edge_cases_level.py::TestExtremeValues::test_postgres_integer_max_is_handled` |
| EC-LV-09 | Rapordaki formül ⌊0,1·√XP⌋+1 ile tam sayı formülü | 0–30.000 XP arasında her değerde aynı sonuç | `test_level_engine.py::TestCalculateLevel::test_matches_floor_sqrt_formula_everywhere` |
| EC-LV-10 | Level 9 → 10 geçişi | Eşik 8.100 XP; maliyet 1.700 XP | `test_level_engine.py::TestCalculateLevel::test_level_9_to_10` |
| EC-LV-11 | Geçersiz seviye (0 veya negatif) | `ValueError` | `test_level_engine.py::TestThresholds::test_invalid_level_raises` |
| EC-LV-12 | Tek adımda çok seviye atlama (0 → 10.000 XP) | 10 seviye atlanır | `test_edge_cases_level.py::TestLevelUpDetectionEdges::test_a_huge_xp_gain_jumps_many_levels` |
| EC-LV-13 | Eşiğe tam 1 XP'lik artış | Seviye atlanır | `test_edge_cases_level.py::TestLevelUpDetectionEdges::test_gain_of_exactly_one_xp_can_level_up` |
| EC-LV-14 | 0 XP'lik artış | Seviye atlanmaz | `test_edge_cases_level.py::TestLevelUpDetectionEdges::test_zero_xp_gain_never_levels_up` |
| EC-LV-15 | XP azalması (sonraki < önceki) | `ValueError` | `test_level_engine.py::TestLevelUpDetection::test_decreasing_xp_raises` |
| EC-LV-16 | Negatif önceki XP | `ValueError` | `test_edge_cases_level.py::TestLevelUpDetectionEdges::test_negative_before_value_raises` |

### 3.3. Streak ve freeze (`streak_engine.py`)

| ID | Senaryo | Beklenen davranış | Test |
|---|---|---|---|
| EC-ST-01 | Aynı gün birden fazla okuma | Streak günde yalnızca 1 kez artar | `test_streak_engine.py::TestUpdateStreak::test_second_read_same_day_does_not_extend_again` |
| EC-ST-02 | Küçük okumalar toplamda 10 sayfaya ulaşır (5 + 5) | Eşiğe ulaşılan istekte streak artar | `test_streak_engine.py::TestUpdateStreak::test_small_reads_add_up_to_qualify` |
| EC-ST-03 | Tam 10 sayfa ve 9 sayfa | 10 sayfa nitelikli, 9 sayfa değil | `test_edge_cases_streak.py::TestNightOwlAndMondayBoundary::test_exactly_ten_pages_qualifies_and_nine_does_not` |
| EC-ST-04 | Aynı istek tekrar gönderilir | Durum değişmez (idempotent) | `test_edge_cases_streak.py::TestIdempotency::test_repeating_the_same_update_changes_nothing` |
| EC-ST-05 | Parça parça istekler (3, 6, 9, 10, 20 sayfa toplam) | Yalnızca 10'a ulaşılan istekte artar, sonra artmaz | `test_edge_cases_streak.py::TestIdempotency::test_below_threshold_requests_never_extend_but_accumulate` |
| EC-ST-06 | `settle_until` iki kez çağrılır | İkinci çağrı hiçbir şey değiştirmez | `test_edge_cases_streak.py::TestIdempotency::test_settling_twice_is_the_same_as_settling_once` |
| EC-ST-07 | 1 gün kaçırıldı, freeze var | Freeze harcanır, seri korunur | `test_streak_engine.py::TestUpdateStreak::test_missed_day_with_freeze_keeps_streak` |
| EC-ST-08 | Freeze günü | Seri artmaz | `test_edge_cases_streak.py::TestFreezeAllowance::test_a_freeze_day_does_not_increase_the_streak` |
| EC-ST-09 | 1 gün kaçırıldı, freeze yok | Seri 0; bugünkü okuma seriyi 1'den başlatır | `test_streak_engine.py::TestUpdateStreak::test_missed_day_without_freeze_drops_streak_to_one` |
| EC-ST-10 | Aynı haftada 2 gün kaçırma | İkinci günde seri bozulur | `test_streak_engine.py::TestFirstReadAndWeekBoundary::test_two_misses_in_the_same_week_break_the_streak` |
| EC-ST-11 | Pazar ve Pazartesi kaçırıldı | İkisi de kurtarılır (farklı hafta kredileri); Salı da kaçırılırsa bozulur | `test_streak_engine.py::TestFirstReadAndWeekBoundary::test_two_misses_across_sunday_monday_boundary_are_both_saved` |
| EC-ST-12 | Haftada 2 freeze kredisi | 2 kaçırma kurtarılır, 3. bozar | `test_edge_cases_streak.py::TestFreezeAllowance::test_two_credits_per_week_save_two_misses_but_not_three` |
| EC-ST-13 | Freeze kredisi 0 | İlk kaçırmada seri bozulur | `test_edge_cases_streak.py::TestFreezeAllowance::test_no_credits_at_all_breaks_on_the_first_miss` |
| EC-ST-14 | Pazartesi günü | Freeze kredisi haftalık değere yenilenir | `test_streak_engine.py::TestSingleDayRules::test_freeze_replenishes_on_monday` |
| EC-ST-15 | Birkaç hafta boyunca kullanılmayan kredi | Birikmez (en fazla 1) | `test_streak_engine.py::TestSingleDayRules::test_credits_do_not_accumulate_across_weeks` |
| EC-ST-16 | Aktif seri yokken gün kaçırma | Hiçbir şey olmaz; freeze harcanmaz | `test_streak_engine.py::TestSingleDayRules::test_unqualified_day_without_streak_changes_nothing` |
| EC-ST-17 | 3 yıllık ara | Seri tam bir kez bozulur (1 freeze + 1 sıfırlama) | `test_edge_cases_streak.py::TestLongAbsence::test_three_year_absence_breaks_the_streak_exactly_once` |
| EC-ST-18 | Uzun aradan sonra dönüş | Seri 1'den başlar; en uzun seri rekoru korunur | `test_edge_cases_streak.py::TestLongAbsence::test_returning_after_a_long_absence_starts_again_from_one` |
| EC-ST-19 | Geçmiş tarihli istek | `ValueError` | `test_streak_engine.py::TestUpdateStreak::test_past_date_raises` |
| EC-ST-20 | Negatif sayfa | `ValueError` | `test_streak_engine.py::TestUpdateStreak::test_negative_pages_raises` |
| EC-ST-21 | Sıra dışı gün işleme | `ValueError` (günler ardışık işlenmeli) | `test_streak_engine.py::TestSingleDayRules::test_days_must_be_sequential` |
| EC-ST-22 | Rastgele gün dizileri | Tembel yeniden oynatma, her günü işlemeyle aynı sonucu verir | `test_streak_engine.py::TestSettleUntilEquivalence::test_lazy_replay_equals_eager` |
| EC-ST-23 | Rastgele gün dizileri | Hiçbir ISO haftasında 1'den fazla freeze harcanmaz | `test_streak_engine.py::TestWeeklyFreezeProperty::test_at_most_one_freeze_per_iso_week` |
| EC-ST-24 | 29 günlük seri + freeze günü + okuma | Seri 30 olur; %25 bonus uygulanır | `test_edge_cases_streak.py::TestStreakAndXpIntegration::test_freeze_keeps_the_multiplier_tier_for_the_next_day` |
| EC-ST-25 | Sıfırlanan seri | Çarpan kaybolur | `test_edge_cases_streak.py::TestStreakAndXpIntegration::test_a_reset_streak_loses_the_multiplier` |
| EC-ST-26 | Çok büyük streak (10⁶, 10¹²) | Yüzde %25'te sabit kalır | `test_edge_cases_streak.py::TestStreakAndXpIntegration::test_streak_percent_is_capped_for_huge_streaks` |
| EC-ST-27 | 31 Aralık → 1 Ocak | Seri kesintisiz sürer | `test_streak_engine.py::TestCalendarTransitions::test_streak_continues_across_new_year` |
| EC-ST-28 | Artık yıl: 28 → 29 Şubat → 1 Mart | Seri kesintisiz sürer | `test_streak_engine.py::TestCalendarTransitions::test_streak_continues_across_leap_day` |
| EC-ST-29 | Artık yılda 29 Şubat atlanır | Kaçırılmış gün sayılır (freeze) | `test_streak_engine.py::TestCalendarTransitions::test_skipping_leap_day_is_a_missed_day` |
| EC-ST-30 | Artık yılda 28 Şubat → 1 Mart doğrudan | Ardışık değil: `ValueError` | `test_streak_engine.py::TestCalendarTransitions::test_feb_28_to_mar_1_is_not_consecutive_in_a_leap_year` |
| EC-ST-31 | Artık olmayan yılda 28 Şubat → 1 Mart | Ardışık gün | `test_streak_engine.py::TestCalendarTransitions::test_common_year_goes_from_feb_28_to_mar_1` |
| EC-ST-32 | Yıl sınırına denk gelen Pazartesi (4 Ocak 2027) | Freeze yenilenir | `test_streak_engine.py::TestCalendarTransitions::test_freeze_replenishes_on_monday_across_year_boundary` |
| EC-ST-33 | Kullanıcının ilk okuması ≥ 10 sayfa | Seri 1'den başlar | `test_streak_engine.py::TestFirstReadAndWeekBoundary::test_first_read_with_enough_pages_starts_streak_at_one` |
| EC-ST-34 | Kullanıcının ilk okuması < 10 sayfa | Seri başlamaz | `test_streak_engine.py::TestFirstReadAndWeekBoundary::test_first_read_below_threshold_does_not_start_streak` |
| EC-ST-35 | 10 sayfanın altında okunan gün | Kaçırılmış gün sayılır | `test_streak_engine.py::TestFirstReadAndWeekBoundary::test_day_below_threshold_counts_as_missed_day` |

### 3.4. Zaman, saat dilimi ve yaz saati (`compute_effective_date`)

| ID | Senaryo | Beklenen davranış | Test |
|---|---|---|---|
| EC-TZ-01 | Gece 23:59 ve 00:01 okumaları | İkisi de aynı etkin güne yazılır | `test_streak_engine.py::TestComputeEffectiveDate::test_23_59_and_00_01_belong_to_the_same_streak_day` |
| EC-TZ-02 | Gece kuşu sınırı 02:59 / 03:00 | 02:59 önceki gün, 03:00 aynı gün | `test_streak_engine.py::TestComputeEffectiveDate::test_night_owl_cutoff_at_0259_and_0300` |
| EC-TZ-03 | 02:59:59,999999 ve 03:00:00 | Mikrosaniye hassasiyetiyle doğru gün | `test_edge_cases_timezone.py::TestPrecisionAndValidation::test_microsecond_before_and_at_the_cutoff` |
| EC-TZ-04 | Aynı an, UTC ve UTC+3 | Farklı etkin gün (yerel saat esas) | `test_streak_engine.py::TestComputeEffectiveDate::test_same_instant_differs_between_utc_and_utc_plus_3` |
| EC-TZ-05 | Yıl sonu gece yarısı | 31 Aralık 22:00 UTC → İstanbul'da 1 Ocak 01:00 → etkin gün 31 Aralık | `test_streak_engine.py::TestComputeEffectiveDate::test_year_end_rollover` |
| EC-TZ-06 | Artık gün (29 Şubat) | 1 Mart gece yarısından sonrası 29 Şubat sayılır | `test_streak_engine.py::TestComputeEffectiveDate::test_leap_year_february_29` |
| EC-TZ-07 | Artık olmayan yılda 1 Mart gece yarısı | 28 Şubat sayılır | `test_streak_engine.py::TestComputeEffectiveDate::test_non_leap_year_february_28` |
| EC-TZ-08 | Pazartesi 00:30 okuması | Pazar günü sayılır | `test_streak_engine.py::TestComputeEffectiveDate::test_monday_after_midnight_counts_as_sunday` |
| EC-TZ-09 | Pazartesi 00:30 okuması ve freeze | Yeni haftanın freeze kredisini yenilemez | `test_edge_cases_streak.py::TestNightOwlAndMondayBoundary::test_monday_after_midnight_belongs_to_sunday_and_does_not_refill_freeze` |
| EC-TZ-10 | Pazartesi 03:30 okuması | Freeze kredisi yenilenir | `test_edge_cases_streak.py::TestNightOwlAndMondayBoundary::test_monday_after_three_oclock_refills_freeze` |
| EC-TZ-11 | Berlin yaz saati başlangıcı (29 Mart 2026) | 01:59 CET → önceki gün; 03:00 CEST → aynı gün | `test_edge_cases_timezone.py::TestDaylightSavingTime::test_berlin_spring_forward` |
| EC-TZ-12 | Berlin yaz saati bitişi (25 Ekim 2026, 02:xx iki kez yaşanır) | Her iki 02:xx de önceki güne yazılır; 03:00 aynı gün | `test_edge_cases_timezone.py::TestDaylightSavingTime::test_berlin_fall_back_repeats_the_02_hour_but_stays_on_the_same_day` |
| EC-TZ-13 | New York yaz saati geçişleri | Gece kuşu sınırı yerel duvar saatine göre uygulanır | `test_edge_cases_timezone.py::TestDaylightSavingTime::test_new_york_spring_forward_and_fall_back` |
| EC-TZ-14 | İstanbul (yaz saati yok, kalıcı UTC+3) | Avrupa yaz saati günlerinde de kayma olmaz | `test_edge_cases_timezone.py::TestDaylightSavingTime::test_istanbul_has_no_daylight_saving_time` |
| EC-TZ-15 | DST geri sarımı boyunca art arda okumalar | Etkin tarih geriye gitmez | `test_edge_cases_timezone.py::TestDaylightSavingTime::test_effective_date_never_goes_backward_during_fall_back` |
| EC-TZ-16 | Yarım saatlik fark (Asia/Kolkata, UTC+5:30) | Yerel 03:00 = 21:30 UTC sınırı doğru | `test_edge_cases_timezone.py::TestUnusualUtcOffsets::test_half_hour_offset_india` |
| EC-TZ-17 | 45 dakikalık fark (Asia/Kathmandu, UTC+5:45) | Yerel 03:00 = 21:15 UTC sınırı doğru | `test_edge_cases_timezone.py::TestUnusualUtcOffsets::test_quarter_hour_offset_nepal` |
| EC-TZ-18 | Uç saat dilimleri (UTC+14 ve UTC−11) | Aynı an iki farklı etkin gün (21 ve 19 Kasım) | `test_edge_cases_timezone.py::TestUnusualUtcOffsets::test_same_instant_spans_two_days_between_the_extreme_zones` |
| EC-TZ-19 | Saat dilimi değiştirerek aynı günü tekrar kazanma | Etkin tarih geri gitmez; gün tekrar kazanılamaz | `test_edge_cases_timezone.py::TestPrecisionAndValidation::test_changing_timezone_cannot_win_the_same_day_twice` |
| EC-TZ-20 | Son etkin tarih bugünden ilerideyse | Sonuç son etkin tarihe sabitlenir | `test_streak_engine.py::TestComputeEffectiveDate::test_never_goes_backward` |
| EC-TZ-21 | `cutoff_hour` 0–23 dışında (**bulunan eksik**) | `ValueError` (eskiden doğrulanmıyordu); 0 ve 23 kabul edilir | `test_edge_cases_timezone.py::TestPrecisionAndValidation::test_cutoff_hour_outside_0_23_raises`<br>`test_edge_cases_timezone.py::TestPrecisionAndValidation::test_cutoff_hour_bounds_are_accepted` |
| EC-TZ-22 | Saat dilimsiz (naive) `datetime` | `ValueError` | `test_streak_engine.py::TestComputeEffectiveDate::test_naive_datetime_raises` |
| EC-TZ-23 | Geçersiz saat dilimi adı | `ValueError` | `test_streak_engine.py::TestComputeEffectiveDate::test_invalid_timezone_raises`<br>`test_edge_cases_timezone.py::TestPrecisionAndValidation::test_unknown_timezone_name_raises` |
| EC-TZ-24 | 23:59 ve 00:01'de iki okuma | Streak yalnızca 1 kez artar | `test_streak_engine.py::TestComputeEffectiveDate::test_reads_at_23_59_and_00_01_extend_streak_only_once` |

### 3.5. Simülatör (`simulator.py`)

| ID | Senaryo | Beklenen davranış | Test |
|---|---|---|---|
| EC-SM-01 | 0 günlük simülasyon | `ValueError` | `test_simulator.py::TestEdgeCasesAndCLI::test_zero_days_raises_error` |
| EC-SM-02 | 1 günlük simülasyon | Tek günlük kayıt | `test_simulator.py::TestEdgeCasesAndCLI::test_single_day_simulation` |
| EC-SM-03 | Günde 1 sayfa | XP kazanılır, streak oluşmaz, freeze harcanmaz | `test_edge_cases_simulator.py::TestPersonaExtremes::test_reading_one_page_a_day_earns_xp_but_never_a_streak` |
| EC-SM-04 | Günde tam 10 sayfa | Kusursuz seri | `test_edge_cases_simulator.py::TestPersonaExtremes::test_exactly_ten_pages_a_day_keeps_a_perfect_streak` |
| EC-SM-05 | Günde 5.000 sayfa | Her gün taban XP tavanda (200) | `test_edge_cases_simulator.py::TestPersonaExtremes::test_huge_daily_reading_hits_the_cap_every_day` |
| EC-SM-06 | Streak eşiği 1 sayfa | Her okuma günü nitelikli | `test_edge_cases_simulator.py::TestPersonaExtremes::test_lowering_the_streak_threshold_to_one_page_counts_every_reading_day` |
| EC-SM-07 | Farklı başlangıç günleri (Pazartesi, Perşembe, 2028 Şubat) | Haftada en fazla 1 freeze | `test_edge_cases_simulator.py::TestStartDateAndLength::test_any_start_weekday_keeps_the_weekly_freeze_rule` |
| EC-SM-08 | 10 yıllık (3.650 gün) simülasyon | Tüm değişmezler (XP toplamı, kitap sayısı, seviye) korunur | `test_edge_cases_simulator.py::TestStartDateAndLength::test_a_ten_year_simulation_keeps_all_invariants` |
| EC-SM-09 | Yıl sonu ve 29 Şubat'ı içeren simülasyon | Hata yok; seri kesintisiz | `test_edge_cases_simulator.py::TestStartDateAndLength::test_simulation_crosses_new_year_and_leap_day_without_errors` |
| EC-SM-10 | Aynı tohum | Aynı sonuç | `test_simulator.py::TestEdgeCasesAndCLI::test_deterministic_with_same_seed` |
| EC-SM-11 | Farklı tohumlar | Farklı sonuçlar | `test_edge_cases_simulator.py::TestRandomness::test_different_seeds_give_different_results` |
| EC-SM-12 | Açık `rng` ve `seed` birlikte | `rng` önceliklidir | `test_edge_cases_simulator.py::TestRandomness::test_explicit_rng_takes_precedence_over_the_seed` |
| EC-SM-13 | Üç personanın karşılaştırması | Her persona kendi alt tohumunu alır | `test_edge_cases_simulator.py::TestRandomness::test_each_persona_gets_its_own_sub_seed` |
| EC-SM-14 | Simülasyon çalışırken | Global `random` durumu bozulmaz | `test_simulator.py::TestInvariants::test_global_random_state_is_untouched` |
| EC-SM-15 | Monte Carlo < 2 koşu | `ValueError` | `test_simulator.py::TestMonteCarlo::test_too_few_runs_raises` |
| EC-SM-16 | Tek değerlik dağılım özeti | `ValueError` | `test_edge_cases_simulator.py::TestRandomness::test_summary_of_a_single_value_raises` |
| EC-SM-17 | Hiç okumayan kullanıcı | 0 XP, Level 1, seri 0 | `test_simulator.py::TestStreakAndFreezeIntegration::test_always_skip_persona_has_zero_xp` |

### 3.6. Paket standartları

| ID | Senaryo | Beklenen davranış | Test |
|---|---|---|---|
| EC-PK-01 | Çekirdek modüllerin içe aktarmaları | Yalnızca standart kütüphane (web çatısı/veritabanı yok) | `test_public_api.py::TestDomainPurity::test_core_modules_only_import_standard_library` |
| EC-PK-02 | Dışa açık tüm fonksiyon ve sınıflar | Docstring'i var | `test_public_api.py::TestPublicApiStandards::test_every_export_has_a_docstring` |
| EC-PK-03 | Dışa açık tüm fonksiyonlar | Tam tip ipuçları var | `test_public_api.py::TestPublicApiStandards::test_every_public_function_has_complete_type_hints` |

---

## 4. Bu Çalışmada Bulunan ve Düzeltilen Hatalar

Matris hazırlanırken iki gerçek eksik ortaya çıktı; ikisi de düzeltildi ve testle sabitlendi.

### 4.1. Seviye ilerleme yüzdesi %100,00 görünebiliyordu (EC-LV-05)

* **Sorun:** `progress_pct`, 2 ondalığa **yuvarlanıyordu**. Seviye aralığı geniştikçe (Level 101 ve üstü) bir sonraki seviyeye 1 XP kala değer 99,995'in üzerine çıkıp **%100,00** olarak görünüyordu; oysa kullanıcı henüz seviye atlamamıştı.
* **Çözüm:** Yüzde artık 2 ondalığa **aşağı yuvarlanıyor** (tam sayı aritmetiğiyle). Böylece %100 yalnızca seviye atlandığında (yeni seviyenin %0'ı olarak) görünür. Mevcut örnekler değişmedi (1.450 XP → %78,57).
* **Test:** `test_progress_just_below_next_level_is_below_100` ve `test_progress_stays_below_100_up_to_the_database_limit` (PostgreSQL `INTEGER` sınırına kadar).

### 4.2. `cutoff_hour` doğrulanmıyordu (EC-TZ-21)

* **Sorun:** `compute_effective_date(..., cutoff_hour=...)` değeri 0–23 dışında (örn. 24 veya −1) verilirse sessizce yanlış gün üretebilirdi.
* **Çözüm:** Aralık dışı değer artık `ValueError` fırlatır.
* **Test:** `test_cutoff_hour_outside_0_23_raises`.

---

## 5. Kapsam ve Sürekli Entegrasyon

GitHub Actions iş akışı (`.github/workflows/gamification-ci.yml`) her push ve pull request'te şunları çalıştırır:

* **ruff**: statik denetim (`E4, E7, E9, F` kuralları)
* **pytest** + **pytest-cov**: `app/core/gamification` için satır kapsamı raporu; kapsam **%95'in altına düşerse** iş akışı başarısız olur
* Python 3.10, 3.12 ve 3.13 sürümlerinde çalışır

Yerelde aynı komutlar:

```bash
python3 -m pip install pytest pytest-cov ruff tzdata
ruff check app/core/gamification tests/test_gamification --select E4,E7,E9,F
python3 -m pytest tests/test_gamification --cov=app.core.gamification --cov-report=term-missing --cov-fail-under=95
```

## 6. Kapsam Dışı (Hafta 5'te ele alınacak)

Aşağıdaki uç durumlar veritabanı ve API katmanına aittir; çekirdek motorda test edilemez:

* aynı kullanıcıdan eşzamanlı iki istek (satır kilidi, `FOR UPDATE`)
* `Idempotency-Key` ile tekrarlanan istek
* kitap bitirme için `UNIQUE(user_id, book_id)` çakışması
* kitabın toplam sayfasını aşan okuma (`422 pages_exceed_book_length`)

Bunlar `docs/04_database_schema_contract.md` içinde tanımlıdır ve Hafta 5 entegrasyon testlerinde (`test_gamification_integration.py`) doğrulanacaktır.
