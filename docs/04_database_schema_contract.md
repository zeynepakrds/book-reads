# BookReads Gamification — Veritabanı Şeması ve API Servis Sözleşmesi (Data Contract)

**Sorumlu:** Matematik Ekibi  
**Muhatap:** Veritabanı ve Backend ekipleri (PostgreSQL / FastAPI)  
**Tarih:** Hafta 2 (sürüm 2: Hafta 5)  
**Durum:** İncelemeye Hazır (Taslak) — Veritabanı ve Backend ekiplerinin onayını bekliyor  
**Referans kod:** `app/core/gamification/` (kurallar), `app/services/gamification/` (servis ve depo), `app/api/v1/` (HTTP)  
**Şema:** `db/migrations/005_gamification.sql`  
**Entegrasyon adımları:** `docs/12_backend_integration_guide.md`  
**Kuralların matematiksel tanımı:** `docs/03_mathematical_modeling.md`  

---

## 1. Amaç ve Kapsam

Bu sözleşme, XP, seviye, streak ve freeze kurallarının PostgreSQL'de nasıl saklandığını ve `POST /api/v1/reading-logs` uç noktasının nasıl davrandığını belirler.

**Temel ilke:** Kural hesapları backend'de yeniden yazılmaz. Backend, `GamificationService` üzerinden `app.core.gamification` paketindeki aynı fonksiyonları çağırır; böylece simülatörde ve testlerde doğrulanan davranış üretimde de aynıdır.

### Sürüm 2'de değişenler (Hafta 2 taslağına göre)

| Konu | Hafta 2 taslağı | Sürüm 2 |
|---|---|---|
| Yol | `/api/v1/gamification/reading-logs` | **`/api/v1/reading-logs`** (yol haritasıyla aynı) |
| XP dökümü | `reading_logs` tablosuna sütun ekleme | Ayrı **`gamification_reading_events`** tablosu; backend'in `reading_logs` tablosuna dokunulmaz |
| Yanıt | iç içe `xp_summary` / `gamification_state` | İç içe alanlar **ve** ön yüz için düz alanlar (`earned_xp`, `new_streak`, `leveled_up`, `xp_to_next_level`) |
| Tekrar (idempotency) | ilk yanıt aynen döner | Aynı anahtar + farklı gövde → `409`; yanıt `Idempotent-Replayed: true` başlığıyla işaretlenir |
| Hata gövdesi | tanımsız | `{"error": {"code", "message", "details": [{"loc", "msg", "type"}]}}` (`docs/06` Bölüm 3.7 ile uyumlu) |

---

## 2. Katmanlar

```
HTTP        app/api/v1/router.py          FastAPI sarmalayıcısı (ince)
            app/api/v1/reading_logs.py    doğrulama ve hata eşleme (çerçeveden bağımsız)
Servis      app/services/gamification/    GamificationService: 8 adımlı iş akışı, tek atomik işlem
Depo        ...memory_repository.py       bellek içi (test)
            ...sql_repository.py          DB-API 2.0: PostgreSQL (üretim), SQLite (test)
Çekirdek    app/core/gamification/        saf Python kurallar (XP, streak, seviye, zaman)
```

Servis veritabanını yalnızca `GamificationRepository` arayüzüyle tanır; kimlik doğrulama backend'den bağımlılık olarak gelir.

---

## 3. PostgreSQL Tabloları

Ayrıntılı DDL: `db/migrations/005_gamification.sql` (tekrar çalıştırılabilir, tek işlem).

| Tablo | Satır başına | Amaç |
|---|---|---|
| `user_gamification` | kullanıcı | XP, seviye, streak, freeze kredisi, saat dilimi, günlük hedef |
| `user_daily_progress` | kullanıcı × gün | günün toplam sayfası; günlük hedef ve streak snapshot'ları; `qualified` bayrağı |
| `streak_events` | kullanıcı × gün | freeze harcanan (`freeze`) ve serinin sıfırlandığı (`break`) günler |
| `gamification_reading_events` | okuma isteği | XP dökümü ve ilk yanıt (`response_snapshot JSONB`); `UNIQUE (user_id, idempotency_key)` |
| `user_completed_books` | kullanıcı × kitap | kitap bitirme XP'si ömür boyu 1 kez: `UNIQUE (user_id, book_id)` |
| `user_completed_quizzes` | kullanıcı × kitap | quiz XP'si kitap başına yalnızca ilk bitirilen turda: `UNIQUE (user_id, quiz_id)`; `quiz_id` kitabın kimliğidir (`books.id`, takım kararı K2) |

### Önemli kurallar

* **Türetilmiş alanlar:** `current_level`, `xp_to_next_level`, `level_progress_pct`, `total_xp` ile **aynı işlemde** `calculate_level(total_xp)` çıktısıyla yazılır; elle güncellenmez.
* **Snapshot'lar:** `daily_target_snapshot` ve `streak_before`, günün **ilk** isteğinde sabitlenir. Gün içinde hedefi değiştirmek bonusu etkilemez; yeni hedef ertesi gün geçerlidir.
* **`qualified`:** günün toplamı 10 sayfaya ulaştığında `TRUE` olur ve geri dönmez.
* **Kitap ilerlemesi:** Bir kitaptaki toplam sayfa, `gamification_reading_events` içinden hesaplanır; kitap katalogdaki sayfa sayısına tam ulaşınca bitmiş sayılır.
* **Kitap bağlantıları:** `gamification_reading_events.book_id` ve `user_completed_books.book_id` alanları `REFERENCES books(id) ON DELETE RESTRICT` kısıtına sahiptir. Katalogda bulunmayan kitaplar için kayıt oluşturulamaz; bu tablolarda referansı bulunan kitaplar silinemez. Şema kurulmadan önce `users(id UUID)` ve `books(id UUID)` tabloları mevcut olmalıdır.
* **Kitap sayfa sayısı** `books` tablosundan (varsayılan `books.page_count`) okunur; istemciden asla alınmaz. Sütun adları farklıysa `SqlNames` ile bildirilir.

### Quiz XP'si (`GamificationService.record_quiz`)

* Quiz turları backend'de yürütülür (`/api/v1/quiz`, `docs/15`). Web ya da başka bir istemci XP hesaplamaz; tur bitince `record_quiz(user_id, quiz_id = kitabın id'si, doğru_sayısı, soru_sayısı)` çağrılır.
* XP = doğru cevap sayısı × `quiz_xp_per_correct` (`config/gamification.yaml`, şu an 5). Seri çarpanı ve günlük 200 XP tavanı quiz XP'sine uygulanmaz.
* XP **kitap başına bir kez** verilir: `user_completed_quizzes` satırı zaten varsa `recorded = False`, XP 0 döner. Tek ve düello modu aynı hakkı paylaşır.
* XP, okuma kaydıyla aynı `user_gamification` satırına aynı atomik işlemde yazılır (toplam XP, seviye). Haftalık XP'ye `completed_at` anına göre sayılır.
* Quiz **seriyi etkilemez**; seri yalnızca okumayla (`POST /api/v1/reading-logs`, günde en az 10 sayfa) ilerler.

### Quiz ve yorum tabloları (Alembic `0006_quiz_and_comments`)

Bu tablolar oyunlaştırma ekibinin değil, içerik modülünündür (`app/db/content.py`); XP tutmazlar. Ayrıntılar `docs/15`.

| Tablo | Satır başına | Amaç |
|---|---|---|
| `quiz_questions` | soru | `book_id → books(id) ON DELETE CASCADE`, `position`, `text`, 4 şıklı `options` (JSON), `correct_index` (0–3), `explanation`, `seed_key` (tekil) |
| `quiz_attempts` | sunucuda yürütülen tur | `user_id`, `book_id` (ikisi de `CASCADE`), `mode` (`tek`/`duello`), `question_ids`, `current_index`, `asked_at` (sorunun sunucu saatiyle başladığı an), `score`, `correct_count`, `fast_correct`, `finished_at` |
| `comments` | yorum | `book_id` (`CASCADE`), `user_id` (üye yorumunda dolu, editör yorumunda `NULL`; `CASCADE`), `author_name/color/icon`, `body`, `likes`, `seed_key` (tekil) |

Quiz XP'si bu tablolara değil, yukarıdaki `user_completed_quizzes` ve `user_gamification` satırlarına yazılır.

---

## 4. Zaman Kuralları (sunucu otoriteli)

1. İstemci saati **kullanılmaz**. Sunucu UTC saatini alır.
2. UTC zamanı, `user_gamification.timezone` ile kullanıcının yerel saatine çevrilir.
3. **Gece kuşu:** Yerel saat 00:00–02:59 ise `effective_date = yerel_tarih − 1 gün`, aksi halde `yerel_tarih` (`compute_effective_date`).
4. `effective_date` geri gitmez: `max(hesaplanan, kullanıcının son effective_date'i)`.
5. **Hafta sınırı:** Freeze haftası `effective_date`'in Pazartesi günüyle başlar; yenileme `process_day` Pazartesi'yi işlerken olur (`freeze_credits = 1`, birikmez).
6. `timezone` yalnızca IANA adı kabul eder; en fazla 30 günde bir değiştirilebilir (uygulama katmanı).

---

## 5. REST Endpoint

### `POST /api/v1/reading-logs`

**Kimlik:** Kullanıcı kimliği (UUID) oturumdan gelir (backend'in kimlik doğrulama bağımlılığı); **istek gövdesinden alınmaz**.

**Başlık:** `Idempotency-Key: <UUID>` — zorunlu.

**Gövde:** yalnızca şu iki alan; başka alan gönderilirse `422`.

```json
{
  "book_id": "b4a8e321-72fc-4cb3-911b-9a8c1f9b3e10",
  "pages_read": 35
}
```

`pages_read`: tam sayı, `1 ≤ pages_read ≤ 1000`.

### Başarılı yanıt — `200 OK`

Örnek: günün ilk oturumu, 35 sayfa, hedef 20 (+15), bugünden önceki streak 7 (bugün 8. gün, %10 → `35 × 10 // 100 = 3`).

```json
{
  "status": "success",
  "reading_log_id": "8f3199bc-c8f9-467a-8b89-8d76d4a5e2f1",
  "effective_date": "2026-11-20",
  "earned_xp": 53,
  "new_streak": 8,
  "is_streak_extended": true,
  "leveled_up": false,
  "current_level": 4,
  "xp_to_next_level": 150,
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
    "levels_gained": 0,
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

Bu örnek, `tests/test_gamification/service_scenarios.py::test_contract_example_is_reproduced_exactly` testiyle her depo türünde birebir doğrulanır.

| Alan | Anlam |
|---|---|
| `earned_xp` / `xp_summary.total_earned_xp` | Bu istekten kazanılan XP (taban + hedef + streak + kitap bitirme) |
| `new_streak` | İstek sonrası güncel seri |
| `is_streak_extended` | Bu istek seriyi artırdı mı (günde en fazla bir istek) |
| `leveled_up` / `levels_gained` | Seviye atlandı mı / kaç seviye atlandı |
| `xp_to_next_level`, `level_progress_pct` | Sonraki seviyeye kalan XP ve seviye içi yüzde (aşağı yuvarlanır) |
| `freeze_days_consumed` | Bu istekte geriye dönük işlenen günlerde freeze harcananlar |
| `remaining_freeze_credits` | Bugün için kullanılabilir freeze kredisi |

Ön yüzün kutlama animasyonu için `earned_xp`, `new_streak`, `leveled_up`, `xp_to_next_level` yeterlidir.

### Tekrar (idempotency)

Aynı `Idempotency-Key` ile aynı gövde tekrar gelirse **yeni XP verilmez**; ilk yanıt aynen `200` ile döner ve `Idempotent-Replayed: true` başlığı eklenir. Aynı anahtar farklı gövdeyle gelirse `409 idempotency_key_reused`.

### Hatalar

| Durum | `error.code` | Ne zaman |
|---|---|---|
| 400 | `idempotency_key_required` | Başlık yok veya boş |
| 400 | `idempotency_key_invalid` | Başlık UUID değil |
| 404 | `user_not_found` | Kullanıcı yok |
| 404 | `book_not_found` | Kitap katalogda yok |
| 409 | `book_already_completed` | Kitap daha önce bitirilmiş |
| 409 | `idempotency_key_reused` | Aynı anahtar farklı istekle kullanıldı |
| 422 | `validation_error` | Gövde nesne değil, alan eksik/fazla, `pages_read` aralık dışı, UUID geçersiz |
| 422 | `pages_exceed_book_length` | Kullanıcının bu kitaptaki toplam sayfası kitabın sayfasını aşıyor |

Gövde (`docs/06` Bölüm 3.7 ile uyumlu): `{"error": {"code": "...", "message": "...", "details": [{"loc": ["body" | "header", "<alan>"], "msg": "...", "type": "..."}]}}` (alan yoksa `details` bulunmaz). Beklenmeyen hatalar yutulmaz (çerçeve `500` döner ve loglar); işlem geri alındığı için veri değişmez.

---

## 6. İş Akışı (tek atomik işlem)

`GamificationService.record_reading` tek bir `transaction()` içinde şunları yapar:

1. Kullanıcı satırını kilitler (PostgreSQL: `SELECT ... FOR UPDATE`; satır yoksa varsayılanlarla oluşturur; kullanıcı yoksa `UserNotFoundError`).
2. `Idempotency-Key` daha önce işlendiyse yanıtı tekrar eder (kilit altında olduğu için eşzamanlı tekrarlar da güvenlidir).
3. Kitabı ve ilerlemesini doğrular (katalog, bitmişlik, sayfa aşımı).
4. `compute_effective_date` ile etkin günü bulur.
5. `settle_until` ile kaçırılan günleri işler; günün ilerleme satırını alır (ilk istekte snapshot'ları sabitler).
6. `calculate_reading_xp` ile okuma XP'sini hesaplar (günlük toplam üzerinden fark).
7. `update_streak` ile seriyi günceller; kitap bittiyse bitirme bonusunu (kullanıcı başına 1 kez) ekler.
8. `calculate_level` / `did_level_up` ile seviyeyi hesaplar; **günlük ilerleme, streak olayları, kullanıcı satırı ve okuma olayını** yazar.

Herhangi bir adımda hata olursa **hiçbiri yazılmaz** (rollback). Bu davranış her adım için tek tek hata enjekte edilerek test edilir.

---

## 7. Hesaplama Kuralları (tek yuvarlama kuralı)

Tüm XP değerleri tam sayıdır ve **aşağı yuvarlanır**; `float`, `round()` veya `ROUND()` kullanılmaz.

| Hesap | Python | SQL (gerekirse) |
|---|---|---|
| Streak bonusu | `base * pct // 100` | `base * pct / 100` (iki tam sayı: tamsayı bölmesi) |
| Kitap bonusu | `min(pages * 20 // 100, 200)` | `LEAST(pages * 20 / 100, 200)` |
| Seviye | `isqrt(total_xp // 100) + 1` | uygulamada hesaplanır |
| Seviye yüzdesi | `10000 * (xp - taban) // aralık / 100` | uygulamada hesaplanır |

---

## 8. Bilinen Sınırlamalar / Sonraki Adımlar

* **Atomiklik kapsamı:** Servis kendi bağlantısında işlem açar; backend'in kendi `reading_logs` satırı farklı bir işlemde yazılıyorsa iki yazma tek işlemde değildir. (Gamification tabloları kendi içinde tamamen atomiktir.) Ortak işlem gerekirse Hafta 7'de bağlantı paylaşımı eklenebilir.
* Quiz uçları bu sözleşmenin dışındadır ve `docs/15_quiz_comments_gamification_api.md`'de tanımlıdır; XP kuralı Bölüm 3'tedir (kitap başına bir kez, `record_quiz`).
* İstek hızı sınırlaması (rate limiting) Backend ekibiyle belirlenmelidir; günlük 200 XP tavanı tek başına yeterli koruma sayılmamalıdır.
* **Liderlik tablosu sıralaması (takım kararı K4)** deterministiktir:
  * `weekly`: haftalık XP ↓ → güncel seri ↓ → toplam XP ↓ → `user_id` ↑
  * `all`: toplam XP ↓ → güncel seri ↓ → `user_id` ↑

  Gamification satırı olmayan üyelerin XP'si ve serisi 0 sayılır. "Güncel seri", profilde (`/gamification/me`) gösterilen değerin aynısıdır: saklanan `current_streak`, `streak_settled_through`'dan bugüne kadar okunmayan günler freeze kurallarıyla işlenerek, kullanıcının kendi saat diliminde hesaplanır. Saklanan değer okuma bırakılınca hemen sıfırlanmadığından sıralamada doğrudan kullanılmaz. Bu hesap SQL'de kurulamayacak kadar karmaşık olduğundan sıralama ve sayfalama `app/services/gamification/read_service.py` içinde yapılır; SQL engellenen ve pasif üyeleri eler. `user_id` tekil olduğu için sıra tamdır: aynı veride bir üye iki sayfada birden görünmez.
* Seviye unvanları `docs/01_xp_and_levels.md` Bölüm 3.2'de tanımlıdır (Level 1–10); API yalnızca sayısal seviyeyi döner, unvan eşlemesi istemcide yapılır. Level 11 ve üstü için unvan tanımsızdır.
* PostgreSQL üzerinde gerçek bir veritabanıyla çalıştırma bu çalışmada yapılamamıştır; SQL, SQLite'ta test edilmiş ve PostgreSQL lehçe çevirisi sahte bağlantıyla doğrulanmıştır (bkz. `docs/12_backend_integration_guide.md`, Bölüm 7).
