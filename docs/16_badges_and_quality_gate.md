# BookReads — Rozet (Badge) Sistemi Şartnamesi ve SonarQube Kalite Kapısı Raporu (Hafta 6)

**Sorumlu:** Matematik Ekibi  
**Kapsam:** `app/core/gamification/badge_evaluator.py`, karmaşıklık refactoring (`simulator.py`, `streak_engine.py`, `constants.py`), `sonar-project.properties`, `gamification-ci.yml` kalite kapısı  
**Durum:** İncelemeye hazır

---

## 1. Rozet (Badge / Achievement) Sistemi Şartnamesi

Rozet değerlendirme motoru (`app/core/gamification/badge_evaluator.py`), diğer çekirdek modüller gibi **saf Python** (yalnızca standart kütüphane) olarak yazılmıştır; web çatısından ve veritabanından bağımsızdır.

### 1.1 Rozet Kataloğu (`BADGE_CATALOG`)

Tüm eşik değerleri `app/core/gamification/constants.py` içinde tanımlıdır (7. haftada `config/gamification.yaml` dosyasına taşınacaktır):

| Kod (`code`) | Başlık | Kategori (`category`) | Koşul (Matematiksel Eşik) | Sabit Adı |
|---|---|---|---|---|
| `first_step` | İlk Adım | `book` | $\text{books\_completed} \ge 1$ | `BADGE_FIRST_STEP_BOOKS` |
| `book_collector` | Kitap Koleksiyoncusu | `book` | $\text{books\_completed} \ge 5$ | `BADGE_BOOK_COLLECTOR_BOOKS` |
| `on_fire` | Alev Aldı | `streak` | $\max(\text{current\_streak}, \text{longest\_streak}) \ge 7$ | `BADGE_ON_FIRE_STREAK` |
| `streak_master` | Seri Ustası | `streak` | $\max(\text{current\_streak}, \text{longest\_streak}) \ge 30$ | `BADGE_STREAK_MASTER_STREAK` |
| `bookworm` | Kitap Kurdu | `pages` | $\text{total\_pages\_read} \ge 1\,000$ | `BADGE_BOOKWORM_PAGES` |
| `marathon_reader` | Maraton Okuru | `pages` | $\text{total\_pages\_read} \ge 5\,000$ | `BADGE_MARATHON_READER_PAGES` |
| `rising_star` | Yükselen Yıldız | `level` | $\text{current\_level} \ge 5$ | `BADGE_RISING_STAR_LEVEL` |
| `literary_sage` | Bilge Okur | `level` | $\text{current\_level} \ge 10$ | `BADGE_LITERARY_SAGE_LEVEL` |

### 1.2 Temel Kurallar ve Değişmezler

1. **İdempotentlik (Tekrarlı Çağrı Güvenliği):**
   `evaluate_badges(metrics, already_earned)` daha önce kazanılmış rozetleri (`already_earned`) bir daha `newly_earned` içine almaz. Aynı metriklerle yapılan ikinci çağrıda `newly_earned == ()` döner.
2. **Kazanılan Rozet Geri Alınmaz:**
   Kullanıcının `current_streak` değeri sonradan sıfırlansa bile, `already_earned` içindeki bir rozet `all_earned_codes` kümesinde kalır ve ilerlemesi `earned=True`, `progress_pct=100.0` olarak raporlanır.
3. **Aşağı Yuvarlanan İlerleme Yüzdesi (Tam Sayı Aritmetiği):**
   Eşik henüz aşılmadıysa:
   $$\text{progress\_pct} = \frac{\lfloor 10\,000 \times \text{current\_value} / \text{threshold} \rfloor}{100}$$
   Böylece `%100.0` yalnızca eşik gerçekten karşılandığında (veya rozet daha önce kazanıldığında) görünür.
4. **Girdi Doğrulaması:**
   Negatif kitap/streak/sayfa sayısı, `current_level < 1`, boş rozet kodu veya katalogda yinelenen kod durumunda `ValueError` fırlatılır.

### 1.3 Veritabanı ve Backend Uyum Notu

`db/migrations/005_gamification.sql` dosyası backend tarafındaki `0004_gamification` Alembic göçü ile şema eşleşme testine bağlı olduğundan Hafta 6'da mevcut SQL şemasına dokunulmamıştır. Backend ekibi rozetleri kalıcı hale getirmek istediğinde artımlı bir sonraki göçte (ör. `0005_gamification_badges`) şu basit tablo eklenebilir:

```sql
CREATE TABLE user_badges (
    user_id     UUID        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    badge_code  VARCHAR(50) NOT NULL,
    earned_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (user_id, badge_code)
);
```

---

## 2. SonarQube Kalite Kapısı ve Refactoring Raporu

### 2.1 Refactoring Özeti (Öncesi vs. Sonrası)

| Metrik / Kontrol | Öncesi (Hafta 5 sonu) | Sonrası (Hafta 6) | Hedef / Eşik |
|---|---|---|---|
| En yüksek Cognitive Complexity (`simulator.py::simulate_user`) | **19** (SonarQube eşiği 15 aşıldı) | **≤ 8** (`_sample_pages_today`, `_settle_books_and_quizzes`, `_simulate_single_day` ayrıştırıldı) | ≤ 10 (SonarQube: ≤ 15) |
| En yüksek Cyclomatic Complexity (`simulator.py`, `streak_engine.py`) | **11+** (`simulate_user`, `format_reference_table`) | **≤ 10** (tüm kaynak fonksiyonlarda) | ≤ 10 |
| `streak_engine.py::process_day` Cognitive Complexity | **9** | **≤ 6** (`_validate_day_inputs`, `_apply_day_rule` ayrıştırıldı) | ≤ 10 |
| Ruff sıkı kaynak kural uyarıları (`E4,E7,E9,F,I,B,UP,C90,SIM,PERF`) | **43 uyarı** (`UP006`, `UP035`, `UP045`, `B905`, `C901`) | **0 uyarı** | 0 |
| Gamification Test Coverage (`pytest --cov`) | **100.00%** (802/802 satır) | **100.00%** (897/897 satır) | ≥ %95 (Yol haritası: ≥ %90) |
| Simülasyon Çıktı Tutarlılığı (`docs/simulation_results.txt`) | Referans | **Birebir aynı (`diff` boş)** | 0 fark |

### 2.2 Otomatik Kalite Kapıları

- **`sonar-project.properties`:** SonarQube / SonarCloud analizi için `app/core/gamification`, `app/services/gamification`, `app/api/v1` kaynak yolları, `tests/test_gamification` test yolu ve `coverage.xml` kapsama raporu tanımlandı.
- **`.github/workflows/gamification-ci.yml`:** Kaynak kodlar için Ruff lint + McCabe karmaşıklık kapısı (`--select E4,E7,E9,F,I,B,UP,C90,SIM,PERF --config "lint.mccabe.max-complexity = 10" --target-version py310`) zorunlu hale getirildi.
- **`tests/test_gamification/test_code_quality.py`:** Tüm kaynak fonksiyonlarında Cognitive Complexity ≤ 10 ve Cyclomatic Complexity ≤ 10 kısıtları ile `sonar-project.properties` varlığı her test koşusunda AST ile doğrulanır.
