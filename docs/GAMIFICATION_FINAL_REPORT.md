# BookReads — Oyunlaştırma (Gamification) Final Teslim Raporu

**Ders:** AI-Based Development  
**Proje:** BookReads (Okuma Takip ve Oyunlaştırma Platformu)  
**Ekip:** Matematik Ekibi (Burak Uçar & Derya Demirkol)  
**Kapsam:** 7 Haftalık Uçtan Uca Tasarım, Modelleme, Çekirdek Motor, Entegrasyon, Kalite Kapısı ve Dengeleme Özeti

---

## 1. Yönetici Özeti ve Mimari

BookReads oyunlaştırma modülü, kullanıcıların sürdürülebilir okuma alışkanlığı kazanmasını teşvik etmek ve puan suistimalini (spam/exploit) önlemek için **7 haftalık artımlı bir planla** geliştirilmiştir.

```mermaid
flowchart LR
    CFG["config/gamification.yaml"] --> LOADER["config_loader.py"]
    LOADER --> CONST["constants.py"]
    CONST --> XP["xp_engine.py"]
    CONST --> STREAK["streak_engine.py"]
    CONST --> LEVEL["level_engine.py"]
    CONST --> BADGE["badge_evaluator.py"]
    XP & STREAK & LEVEL --> SIM["simulator.py (Monte Carlo)"]
    XP & STREAK & LEVEL --> SVC["GamificationService"]
    SVC --> REPO["SqlGamificationRepository (SQLite / PostgreSQL 16)"]
    SVC --> API["POST /api/v1/reading-logs (FastAPI + Idempotency)"]
```

### Temel Tasarım İlkeleri
1. **Saf Python Çekirdek (`app/core/gamification/`):** Web çatısı ve veritabanından tamamen bağımsızdır; üçüncü parti bağımlılık içermez (`TestDomainPurity` ile CI'da denetlenir).
2. **Tam Sayı Aritmetiği ve Oturum Bölme Bağımsızlığı:** Tüm XP ve seviye hesapları tam sayı taban yuvarlamasıyla yapılır; günlük XP, kümülatif fonksiyonun farkı olarak hesaplandığından kullanıcı sayfalarını kaç oturuma bölerse bölsün günlük toplam değişmez.
3. **Tek Kaynaklı Konfigürasyon (`config/gamification.yaml`):** Tüm oyun ekonomisi katsayıları YAML dosyasından yüklenir ve başlangıçta doğrulanır.

---

## 2. Matematiksel Model Özeti

### 2.1 Kademeli Azalan Getiri (Soft Cap) ve Günlük Tavan
Günlük toplam $s$ sayfa için taban XP fonksiyonu:

$$f(s) = \min\!\left(200,\ \left\lfloor \begin{cases} 1.0\,s, & 0 \le s \le 100 \\ 100 + 0.5\,(s - 100), & 100 < s \le 250 \\ 175 + 0.1\,(s - 250), & s > 250 \end{cases} \right\rfloor \right)$$

- **Günlük hedef bonusu:** Günlük toplam sayfa kullanıcı hedefine ulaştığında günde 1 kez **+15 XP**.
- **Kitap bitirme bonusu:** $\min(\lfloor 0.20 \times \text{sayfa} \rfloor,\ 200)$ XP (kitap başına en fazla 1 kez, `UNIQUE(user_id, book_id)`).
- **Quiz bonusu:** Doğru cevap başına **+5 XP** (`UNIQUE(user_id, quiz_id)`).

### 2.2 Streak Çarpanı, Freeze ve Gece Kuşu Kuralı
- **Nitelikli gün eşiği:** Günde en az **10 sayfa** (duyarlılık analizi: `docs/03` Bölüm 3.5).
- **Streak çarpanı (yalnızca taban XP'ye):** 7–13 gün **+%10**, 14–29 gün **+%15**, 30+ gün **+%25**.
- **Haftalık Freeze:** Her Pazartesi yerel `effective_date` başlangıcında **1 kredi** olarak setlenir (birikmez).
- **Gece kuşu toleransı:** Kullanıcının IANA saat diliminde **00:00–02:59** arası okumalar bir önceki güne (`effective_date`) yazılır; saat dilimi değişikliğiyle geçmişe dönük gün kazanılamaz.

### 2.3 Kuadratik Seviye Eğrisi
$$\text{Threshold}(L) = 100 \cdot (L - 1)^2, \qquad \text{Level}(\text{XP}) = \left\lfloor \sqrt{\lfloor \text{XP} / 100 \rfloor} \right\rfloor + 1, \qquad \Delta \text{XP}(L) = 100 \cdot (2L - 1)$$

### 2.4 Rozet (Badge) Sistemi
`app/core/gamification/badge_evaluator.py` üzerinde **8 rozet** (4 kategori: kitap, streak, sayfa, seviye) tanımlıdır: `first_step` (1 kitap), `book_collector` (5 kitap), `on_fire` (7 gün streak), `streak_master` (30 gün streak), `bookworm` (1.000 sayfa), `marathon_reader` (5.000 sayfa), `rising_star` (Seviye 5), `literary_sage` (Seviye 10). Değerlendirme idempotenttir ve kazanılan rozet geri alınmaz.

---

## 3. Monte Carlo Ekonomi Dengeleme Sonuçları (1.000 Koşu, `seed=42`)

Yeniden üretim komutu: `python3 -m app.core.gamification.simulator --all --runs 1000 --seed 42`

| Metrik (90. Gün, Ort. ± SS) | Casual | Regular | Hardcore |
|---|---|---|---|
| Toplam Okunan Sayfa | 634 ± 58 | 2.025 ± 100 | 4.803 ± 164 |
| Toplam Kazanılan XP | 1.320 ± 183 | 3.635 ± 205 | 8.221 ± 276 |
| Seviye — Medyan (P10–P90) | 4 (4–5) | 7 (6–7) | 10 (9–10) |
| Bitirilen Kitap | 2,8 ± 0,5 | 6,7 ± 0,5 | 13,2 ± 0,6 |
| En Uzun Streak (gün) | 5,1 ± 1,7 | 23,6 ± 9,7 | 65,6 ± 21,9 |
| Kullanılan Freeze | 12,5 ± 1,0 | 6,9 ± 1,9 | 2,4 ± 1,4 |

**Dengeleme bulguları:**
- Üç persona arasında 30/60/90 günlük ilerleme net biçimde ayrışır (`Casual < Regular < Hardcore`).
- Günlük 200 XP tavanı sayesinde uç değer/spam girişleri seviyeyi kırmaz.
- `min_pages_for_streak = 10` varsayılanı Casual okurda yüksek freeze tüketimine yol açtığından `config/gamification.yaml` üzerinden tek satırla `5` sayfaya esnetilebilir (bkz. `tests/test_gamification/test_economy_balancing.py`).

---

## 4. Konfigürasyon Yönetimi (`config/gamification.yaml`)

Hafta 7 ile tüm sabitler `config/gamification.yaml` dosyasına taşınmış ve `app/core/gamification/config_loader.py` üzerinden başlangıçta doğrulanarak yüklenir hale getirilmiştir:

| Bölüm | Yönetilen Parametreler |
|---|---|
| `xp` | `scale`, `tiers`, `daily_base_xp_cap`, `target_bonus_xp`, `book_completion_percent`, `max_book_completion_xp`, `quiz_xp_per_correct` |
| `streak` | `min_pages_for_streak`, `tiers`, `freeze_credits_per_week`, `night_owl_cutoff_hour` |
| `level` | `xp_base` |
| `badges` | 8 rozetin tamamının eşik değerleri |
| `defaults` | `timezone`, `daily_target_pages`, `max_pages_per_request` |

---

## 5. Kalite Kapısı, Test ve CI Metrikleri

| Kalite Metriği | Ölçülen Değer | Eşik / Hedef |
|---|---|---|
| Gamification Birim + Entegrasyon + Dengeleme Testleri | **973 test (tümü yeşil)** | %100 geçer |
| Gamification Kod Kapsamı (`pytest --cov`) | **100.00% (1.012 / 1.012 satır)** | ≥ %95 (Yol haritası: ≥ %90) |
| Maksimum Cognitive Complexity (`test_code_quality.py`) | **≤ 10** | ≤ 10 (SonarQube: ≤ 15) |
| Maksimum Cyclomatic Complexity (`ruff C901` & AST) | **≤ 10** | ≤ 10 |
| Ruff Statik Analiz (`E4,E7,E9,F,I,B,UP,C90,SIM,PERF`) | **0 uyarı** | 0 |
| Veritabanı Doğrulaması | **SQLite + PostgreSQL 16 CI + `0004_gamification` Alembic** | Tam şema eşleşmesi |

---

## 6. 7 Haftalık Teslimat Haritası

| Hafta | Teslimat | İlgili Belgeler / Modüller |
|---|---|---|
| 1 | XP ve Streak şartnameleri | `docs/01_xp_and_levels.md`, `docs/02_streaks_and_freezes.md` |
| 2 | Matematiksel modelleme, Monte Carlo simülasyonu ve DB/API sözleşmesi | `docs/03_mathematical_modeling.md`, `docs/04_database_schema_contract.md`, `docs/simulation_results.txt` |
| 3 | Saf Python çekirdek motoru | `app/core/gamification/` (`xp_engine`, `streak_engine`, `level_engine`, `simulator`) |
| 4 | Edge Case matrisi, TDD testleri ve GitHub Actions CI | `docs/05_edge_case_matrix.md`, `.github/workflows/gamification-ci.yml` |
| 5 | PostgreSQL şeması, servis, SQL deposu ve FastAPI ucu | `db/migrations/005_gamification.sql`, `app/services/gamification/`, `app/api/v1/`, `docs/12_backend_integration_guide.md` |
| 6 | Rozet motoru ve SonarQube kalite kapısı | `badge_evaluator.py`, `sonar-project.properties`, `test_code_quality.py`, `docs/16_badges_and_quality_gate.md` |
| 7 | YAML konfigürasyonu, ekonomi dengeleme ve final raporu | `config/gamification.yaml`, `config_loader.py`, `test_economy_balancing.py`, `docs/GAMIFICATION_FINAL_REPORT.md` |
