# BookReads Gamification — Veritabanı Şeması ve API Servis Sözleşmesi (Data Contract)

**Sorumlu:** Matematik Ekibi  
**Muhatap:** Veritabanı ve Backend ekipleri (PostgreSQL / FastAPI)  
**Tarih:** Hafta 2  
**Durum:** İncelemeye Hazır (Taslak) — Veritabanı ve Backend ekiplerinin onayını bekliyor  
**Referans kod:** `app/core/gamification/` (`xp_engine.py`, `streak_engine.py`, `level_engine.py`)  
**Kuralların matematiksel tanımı:** `docs/03_mathematical_modeling.md`

---

## 1. Amaç ve Kapsam

Bu sözleşme, Matematik ekibinin tasarladığı XP, seviye, streak ve freeze kurallarının PostgreSQL'de nasıl saklanacağını ve FastAPI üzerinden nasıl sunulacağını belirler.

**Temel ilke:** Kural hesapları backend'de yeniden yazılmaz. Backend, `app.core.gamification` paketindeki aynı fonksiyonları çağırır (`calculate_reading_xp`, `calculate_book_completion_xp`, `calculate_level`, `did_level_up`, `update_streak`, `settle_until`, `compute_effective_date`). Böylece simülatörde test edilen davranış ile üretimdeki davranış aynı kodla çalışır.

---

## 2. PostgreSQL Tabloları

### 2.1. `user_gamification` (kullanıcı başına 1 satır)

> **Türetilmiş alanlar:** `current_level`, `xp_to_next_level` ve `level_progress_pct`, `total_xp`'den türetilir. Bu alanlar yalnızca `calculate_level(total_xp)` çıktısıyla, `total_xp` ile **aynı transaction içinde** yazılır; elle güncellenmez.

```sql
CREATE TABLE user_gamification (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,

    -- Zaman hesaplarının tek yetkili kaynağı (IANA adı; uygulama katmanında doğrulanır)
    timezone VARCHAR(50) NOT NULL DEFAULT 'Europe/Istanbul',
    timezone_changed_at TIMESTAMP WITH TIME ZONE NULL,   -- değişiklik en fazla 30 günde bir

    -- Günlük hedef (sunucuda tutulur; istemci isteğiyle gönderilmez)
    daily_target_pages INTEGER NOT NULL DEFAULT 20
        CHECK (daily_target_pages BETWEEN 1 AND 500),

    -- XP ve seviye
    total_xp INTEGER NOT NULL DEFAULT 0 CHECK (total_xp >= 0),
    current_level INTEGER NOT NULL DEFAULT 1 CHECK (current_level >= 1),
    xp_to_next_level INTEGER NOT NULL DEFAULT 100 CHECK (xp_to_next_level >= 0),
    level_progress_pct NUMERIC(5, 2) NOT NULL DEFAULT 0.00
        CHECK (level_progress_pct >= 0 AND level_progress_pct <= 100),

    -- Streak / freeze durumu (streak_engine.StreakState ile birebir)
    current_streak INTEGER NOT NULL DEFAULT 0 CHECK (current_streak >= 0),
    longest_streak INTEGER NOT NULL DEFAULT 0 CHECK (longest_streak >= 0),
    freeze_credits INTEGER NOT NULL DEFAULT 1 CHECK (freeze_credits BETWEEN 0 AND 1),
    streak_settled_through DATE NULL,   -- işlenmiş son gün (effective_date, dahil)

    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX idx_user_gamification_total_xp ON user_gamification(total_xp DESC);
CREATE INDEX idx_user_gamification_current_streak ON user_gamification(current_streak DESC);
```

### 2.2. `user_daily_progress` (kullanıcı × gün)

Günlük XP tavanı, hedef bonusu ve streak niteliği **günün toplam sayfasına** bağlıdır; bu yüzden gün bazlı toplamlar burada tutulur. `already_read_today` değeri bu tablodan gelir.

```sql
CREATE TABLE user_daily_progress (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    effective_date DATE NOT NULL,
    daily_target_snapshot INTEGER NOT NULL CHECK (daily_target_snapshot BETWEEN 1 AND 500),
    streak_before INTEGER NOT NULL CHECK (streak_before >= 0),
    pages_total INTEGER NOT NULL DEFAULT 0 CHECK (pages_total >= 0),
    qualified BOOLEAN NOT NULL DEFAULT FALSE,
    PRIMARY KEY (user_id, effective_date)
);
```

* `daily_target_snapshot` ve `streak_before`, günün **ilk** isteğinde sabitlenir. Gün içinde hedefi değiştirmek bonusu etkilemez; yeni hedef ertesi günden geçerlidir.
* `qualified`: `pages_total >= 10` olduğu anda `TRUE` olur ve geri dönmez.

### 2.3. `streak_events` (geçmiş / denetim kaydı)

```sql
CREATE TABLE streak_events (
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    event_date DATE NOT NULL,
    event_type VARCHAR(10) NOT NULL CHECK (event_type IN ('freeze', 'break')),
    PRIMARY KEY (user_id, event_date)
);
```

`settle_until` kaçırılan günleri işlerken, freeze harcanan günler `'freeze'`, serinin sıfırlandığı gün `'break'` olarak yazılır.

### 2.4. `reading_logs` (mevcut tabloya eklenecek alanlar)

```sql
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS effective_date DATE NOT NULL DEFAULT CURRENT_DATE;
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS idempotency_key UUID NOT NULL DEFAULT gen_random_uuid();
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS base_xp INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS target_bonus_xp INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS streak_multiplier_xp INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS book_completion_xp INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS total_earned_xp INTEGER NOT NULL DEFAULT 0;
ALTER TABLE reading_logs ADD COLUMN IF NOT EXISTS is_streak_extended BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE reading_logs ADD CONSTRAINT chk_reading_logs_pages CHECK (pages_read BETWEEN 1 AND 1000);
ALTER TABLE reading_logs ADD CONSTRAINT uq_reading_logs_idempotency UNIQUE (user_id, idempotency_key);
```

`total_earned_xp = base_xp + target_bonus_xp + streak_multiplier_xp + book_completion_xp`. (Quiz XP ayrı uçtan, `user_completed_quizzes` üzerinden verilir.)

### 2.5. Tekil ödül kısıtları (kitap ve quiz suistimalini önleme)

```sql
-- Aynı kitap, kullanıcı başına ömür boyu en fazla 1 kez bitirme XP'si verir
CREATE TABLE user_completed_books (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    book_id UUID NOT NULL,
    book_pages INTEGER NOT NULL CHECK (book_pages > 0),   -- kitap kataloğundan (sunucu), istemciden değil
    awarded_xp INTEGER NOT NULL CHECK (awarded_xp >= 0),
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_book_completion UNIQUE (user_id, book_id)
);

-- Quiz XP'si yalnızca İLK denemede verilir (sonraki denemeler XP üretmez)
CREATE TABLE user_completed_quizzes (
    id BIGSERIAL PRIMARY KEY,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    quiz_id UUID NOT NULL,
    correct_answers INTEGER NOT NULL CHECK (correct_answers >= 0),
    total_questions INTEGER NOT NULL CHECK (total_questions > 0),
    awarded_xp INTEGER NOT NULL CHECK (awarded_xp >= 0),
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_user_quiz_completion UNIQUE (user_id, quiz_id),
    CONSTRAINT chk_quiz_correct_le_total CHECK (correct_answers <= total_questions)
);
```

Kayıt, `INSERT ... ON CONFLICT DO NOTHING` ile yapılır; **yalnızca satır gerçekten eklendiyse** XP verilir.

---

## 3. Zaman Kuralları (sunucu otoriteli)

1. İstemci saati **kullanılmaz**. Sunucu `datetime.now(timezone.utc)` alır.
2. UTC zamanı, `user_gamification.timezone` ile kullanıcının yerel saatine çevrilir.
3. **Gece kuşu kuralı:** Yerel saat 00:00–02:59 ise `effective_date = yerel_tarih - 1 gün`, aksi halde `yerel_tarih`. (Uygulama: `compute_effective_date`.)
4. `effective_date` geri gitmez: `effective_date = max(hesaplanan, kullanıcının_son_effective_date'i)` (saat dilimi değişikliğiyle gün kazanılmasını önler).
5. **Hafta sınırı:** Freeze haftası **effective_date**'in Pazartesi günüyle başlar. Pazartesi 01:30'daki bir okuma Pazar günü sayılır ve yeni haftanın freeze kredisine dokunmaz. Yenileme, `process_day` Pazartesi gününü işlerken olur (`freeze_credits = 1`, birikmez).
6. `timezone` yalnızca IANA listesindeki değerleri kabul eder ve en fazla 30 günde bir değiştirilebilir.

---

## 4. REST Endpoint

### 4.1. `POST /api/v1/gamification/reading-logs`

**Başlık:** `Idempotency-Key: <UUID>` (zorunlu). Aynı anahtarla tekrar gelen istek yeni XP üretmez; ilk yanıt aynen (200) döner.

**İstek gövdesi:** (`daily_target`, `reading_date`, `client_local_time` **yoktur**)

```json
{
  "book_id": "b4a8e321-72fc-4cb3-911b-9a8c1f9b3e10",
  "pages_read": 35
}
```

**Doğrulamalar:** `1 <= pages_read <= 1000`; `book_id` katalogda olmalı; kitap daha önce bitirilmişse `409 book_already_completed`; kullanıcının bu kitaptaki toplam sayfası kitabın sayfa sayısını aşıyorsa `422 pages_exceed_book_length`.

**Başarılı yanıt (200):**

Örnek: günün ilk oturumu, 35 sayfa, hedef 20 (+15), bugünden önceki streak 7 (bugün 8. gün, %10 → `35 * 10 // 100 = 3`).

```json
{
  "status": "success",
  "reading_log_id": "8f3199bc-c8f9-467a-8b89-8d76d4a5e2f1",
  "effective_date": "2026-11-20",
  "xp_summary": {
    "base_xp": 35,
    "target_bonus_xp": 15,
    "streak_multiplier_xp": 3,
    "book_completion_xp": 0,
    "total_earned_xp": 53
  },
  "gamification_state": {
    "total_xp": 1450,
    "current_level": 4,
    "leveled_up": false,
    "xp_to_next_level": 150,
    "level_progress_pct": 78.57,
    "current_streak": 8,
    "longest_streak": 14,
    "is_streak_extended": true,
    "freeze_days_consumed": [],
    "remaining_freeze_credits": 1
  },
  "book": {
    "book_id": "b4a8e321-72fc-4cb3-911b-9a8c1f9b3e10",
    "completed": false
  }
}
```

`freeze_days_consumed`: Bu istek sırasında geriye dönük işlenen (kaçırılan) günlerden freeze harcananların tarihleri.

**Alan tanımları (isim standardı):**

| Alan | Anlam |
|---|---|
| `base_xp` | Bu oturumun taban XP'si (günlük kümülatif farkı) |
| `target_bonus_xp` | Günlük hedef bu oturumda tamamlandıysa 15, değilse 0 |
| `streak_multiplier_xp` | Streak bonusu (tam sayı bölmesi) |
| `book_completion_xp` | Kitap bu istekle bittiyse bitirme bonusu, yoksa 0 |
| `total_earned_xp` | Yukarıdaki dört alanın toplamı (DB `reading_logs.total_earned_xp` ile aynı) |

`xp_engine.calculate_reading_xp` çıktısındaki `base_plus_target_xp` ve `reading_total_xp` ara değerlerdir; API'de gösterilmez.

---

## 5. Backend İş Akışı (tek transaction)

```python
from app.core.gamification import (
    StreakState, calculate_book_completion_xp, calculate_level, calculate_reading_xp,
    compute_effective_date, did_level_up, settle_until, update_streak,
)

# 1. Zaman (sunucu saati; kullanıcının kayıtlı saat dilimi)
effective_date = compute_effective_date(now_utc, user.timezone, last_effective_date)

# 2. Kilitle (eşzamanlı isteklerde çifte XP'yi önler)
#    SELECT ... FROM user_gamification WHERE user_id = :u FOR UPDATE
state = StreakState(user.current_streak, user.longest_streak,
                    user.freeze_credits, user.streak_settled_through)

# 3. Günün ilk isteğinde "bugünden önceki streak"i belirle (kaçırılan günler işlenmiş halde)
settled, _ = settle_until(state, effective_date)

# 4. Günlük ilerleme satırını al / oluştur (günün ilk isteğinde snapshot'ları sabitle)
progress = get_or_create_daily_progress(
    user_id, effective_date,
    daily_target_snapshot=user.daily_target_pages,
    streak_before=settled.current_streak,
)

# 5. Okuma XP'si
xp = calculate_reading_xp(
    pages_read=req.pages_read,
    daily_target=progress.daily_target_snapshot,
    already_read_today=progress.pages_total,
    streak_before=progress.streak_before,
)

# 6. Streak: kaçırılan günleri işler, bugün yeterliyse (toplam >= 10) streak'i bir kez artırır
new_total_pages = progress.pages_total + req.pages_read
update = update_streak(state, effective_date, new_total_pages)
#    update.state              -> user_gamification streak alanları
#    update.is_extended        -> reading_logs.is_streak_extended
#    update.freeze_days        -> streak_events ('freeze'); update.reset_days -> streak_events ('break')
#    update.freeze_credits_available -> yanıttaki remaining_freeze_credits
progress.qualified = progress.qualified or update.is_extended

# 7. Kitap bitti mi? (sunucu kataloğundaki sayfa sayısıyla)
#    SUM(pages_read) + req.pages_read == book.pages  ise:
#    INSERT INTO user_completed_books ... ON CONFLICT DO NOTHING
#    satır eklendiyse book_completion_xp = calculate_book_completion_xp(book.pages)

# 8. Toplamlar, seviye ve kayıtlar
total_earned = xp["reading_total_xp"] + book_completion_xp
new_total_xp = user.total_xp + total_earned
level = calculate_level(new_total_xp)           # LevelProgress(level, next_level_threshold, xp_to_next_level, progress_pct)
leveled_up = did_level_up(user.total_xp, new_total_xp)
#    reading_logs, user_daily_progress, user_gamification güncellenir (aynı transaction)
```

**Önemli:** `already_read_today` ve `streak_before` yalnızca `user_daily_progress` satırından okunur; hiçbir zaman istemciden alınmaz.

---

## 6. Hesaplama Kuralları (tek yuvarlama kuralı)

Tüm XP değerleri tam sayıdır ve **aşağı yuvarlanır**. Float, `round()` veya `ROUND()` kullanılmaz.

| Hesap | Python | SQL (varsa) |
|---|---|---|
| Streak bonusu | `base * pct // 100` | `base * pct / 100` (iki tam sayı: tamsayı bölmesi) |
| Kitap bonusu | `min(pages * 20 // 100, 200)` | `LEAST(pages * 20 / 100, 200)` |
| Seviye | `isqrt(total_xp) // 10 + 1` | uygulamada hesaplanır |

---

## 7. Bilinen Sınırlamalar / Sonraki Adımlar

* Quiz uç noktası bu sözleşmenin dışındadır; yalnızca tablo ve "ilk deneme" kuralı tanımlıdır.
* Bot/otomasyon koruması için istek hızı sınırlaması (rate limiting) Backend ekibiyle belirlenmelidir; günlük 200 XP tavanı tek başına yeterli koruma sayılmamalıdır.
* Liderlik tablosu sıralama kuralları (eşitlik bozma) belirlenmemiştir.
* Seviye unvanları `docs/01_xp_and_levels.md` Bölüm 3.2'de tanımlıdır (Level 1–10). API yalnızca sayısal seviyeyi döner; unvan eşlemesi istemcide yapılır. Level 11 ve üstü için unvan tanımsızdır (karar bekliyor).
