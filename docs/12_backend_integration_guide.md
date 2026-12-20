# BookReads Gamification — Backend Entegrasyon Kılavuzu (Hafta 5)

**Sorumlu:** Matematik Ekibi  
**Muhatap:** Backend (FastAPI) ve Veritabanı (PostgreSQL) ekipleri  
**Durum:** İncelemeye Hazır (Taslak)  
**İlgili belgeler:** `docs/04_database_schema_contract.md` (sözleşme), `docs/02_streaks_and_freezes.md`, `docs/01_xp_and_levels.md`

Bu kılavuz, oyunlaştırma çekirdeğinin mevcut FastAPI uygulamasına nasıl bağlanacağını anlatır.

---

## 1. Ne teslim ediliyoruz?

| Parça | Dosya | Backend'in yapacağı |
|---|---|---|
| Kurallar (XP, streak, seviye, zaman) | `app/core/gamification/` | Hiçbir şey; olduğu gibi kullanılır |
| Servis (iş akışı, tek atomik işlem) | `app/services/gamification/service.py` | Bir kez oluşturup bağımlılık olarak verir |
| PostgreSQL deposu | `app/services/gamification/sql_repository.py` | Bağlantı fonksiyonunu ve tablo adlarını verir |
| Şema | `db/migrations/005_gamification.sql` | Migration aracına ekler ve çalıştırır |
| HTTP | `app/api/v1/reading_logs.py`, `router.py` | Router'ı uygulamaya ekler, kimlik bağımlılığını verir |

---

## 2. Beş adımda entegrasyon

### Adım 1 — Şemayı çalıştır
`db/migrations/005_gamification.sql` dosyasını (Alembic/Flyway/elle) çalıştırın. Dosya tekrar çalıştırılabilirdir (`IF NOT EXISTS`) ve tek işlemdir. **Önkoşul:** `users(id UUID)` ve `books(id UUID)` tabloları önceden mevcut olmalıdır. `gamification_reading_events.book_id` ve `user_completed_books.book_id` alanları `REFERENCES books(id) ON DELETE RESTRICT` ile kitap kataloğuna bağlanır; ilişkili okuma veya tamamlama kaydı bulunan kitaplar silinemez.

### Adım 2 — Tablo adlarını bildir
Kullanıcı ve kitap tablolarınız varsayılanlardan (`users.id`, `books.id`, `books.page_count`) farklıysa:

```python
from app.services.gamification.sql_repository import SqlNames

names = SqlNames(users_table="users", users_id="id",
                 books_table="books", books_id="id", books_pages="page_count")
```

**Not:** `SqlNames` yalnızca depo sorgularını yapılandırır. Tablo veya kimlik sütunu adları farklıysa migration içindeki foreign key referansları da uyarlanmalıdır.

### Adım 3 — Depoyu ve servisi oluştur

```python
import psycopg                      # psycopg 3 (psycopg2 de çalışır)
from app.services.gamification import GamificationService
from app.services.gamification.sql_repository import SqlGamificationRepository

def connect():
    return psycopg.connect(DATABASE_URL)          # her işlem için yeni (veya havuzdan) bağlantı

repository = SqlGamificationRepository(connect, dialect="postgresql", names=names)
service = GamificationService(repository)
```

* `connect` bir bağlantı havuzundan bağlantı döndürebilir; servis işlem sonunda `close()` çağırır (havuzda bu, bağlantıyı iade eder).
* SQLAlchemy kullanıyorsanız: `lambda: engine.raw_connection()` (DB-API bağlantısı döner, `close()` havuza iade eder).

### Adım 4 — Bağımlılıkları tanımla

```python
def get_gamification_service() -> GamificationService:
    return service

# Mevcut kimlik doğrulamanız: oturumdaki kullanıcının UUID'sini (metin) döndürmeli
def get_current_user_id(...) -> str:
    ...
```

### Adım 5 — Router'ı ekle

```python
from fastapi import FastAPI
from app.api.v1.router import create_router

app = FastAPI()
app.include_router(create_router(get_gamification_service, get_current_user_id))
```

Sonuç: `POST /api/v1/reading-logs` (`Idempotency-Key` başlığı + `{"book_id", "pages_read"}` gövdesi).

---

## 3. Mevcut `reading-logs` uç noktanız varsa

İki seçenek vardır:

**A) Yeni router'ı kullanın (önerilen).** Eski uç noktayı kaldırın; kitap/okuma geçmişini `gamification_reading_events` zaten tutar.

**B) Eski uç noktanızın içinden servisi çağırın.** Kendi `reading_logs` satırınızı yazdıktan sonra:

```python
from app.services.gamification import ReadingLogCommand

outcome = service.record_reading(ReadingLogCommand(
    user_id=str(current_user.id), book_id=str(payload.book_id), pages_read=payload.pages_read,
    idempotency_key=str(idempotency_key), reading_log_id=str(new_log.id)))
return outcome.body            # sözleşmedeki yanıt gövdesi
```

`reading_log_id` verilirse yanıttaki `reading_log_id` ve olay kimliği bu değer olur. Servis hataları (`BookNotFoundError`, `PagesExceedBookLengthError` vb.) `app.services.gamification.errors` içindedir; eşleme tablosu için `app/api/v1/reading_logs.py::ERROR_STATUS`.

> ⚠️ **Atomiklik kapsamı:** Servis kendi bağlantısında işlem açar. B seçeneğinde sizin `reading_logs` yazmanız ile gamification yazmaları **farklı işlemlerdedir**. Gamification tabloları kendi içinde tamamen atomiktir; iki yazmanın tek işlemde olması gerekiyorsa bunu birlikte planlayalım (Hafta 7).

---

## 4. Backend ekibine sorularımız

Aşağıdaki cevaplar entegrasyonu belirler; lütfen yanıtlayın:

1. **Kimlik türü:** `users.id` UUID mi? (Tablolarımız UUID varsayar; tamsayıysa şemayı ve doğrulamayı uyarlarız.)
2. **Kitap tablosu:** Tablo ve sayfa sayısı sütununun adı nedir? (`SqlNames` ile bildirilir.)
3. **Mevcut `reading-logs` uç noktası** var mı? Varsa A veya B seçeneğinden hangisi?
4. **Kimlik doğrulama:** Kullanıcı kimliği nasıl çözülüyor (JWT, oturum)? Bağımlılık fonksiyonunun adı?
5. **Veritabanı erişimi:** psycopg, SQLAlchemy veya başka bir sürücü? Bağlantı havuzu var mı?
6. **Migration aracı:** Alembic, Flyway veya elle SQL?
7. **Kullanıcı kaydında** `user_gamification` satırı oluşturuluyor mu? (Servis satırı ilk okumada otomatik oluşturur; ayrıca oluşturmanız gerekmez.)
8. **Saat dilimi ve günlük hedef:** Kullanıcı ayarlarında bu alanlar var mı? (Yoksa varsayılanlar `Europe/Istanbul` ve 20 sayfa; kullanıcı ayarı ekranı gerekir.)
9. **İstek hızı sınırlaması** (rate limiting) nerede uygulanıyor?

---

## 5. Davranış özeti (backend'in bilmesi gerekenler)

* Kullanıcı kimliği **yalnızca oturumdan** gelir; gövdeden gelen `user_id` reddedilir (`422`).
* Gövdedeki tanınmayan alanlar (örn. `daily_target`, `client_local_time`) reddedilir (`422`); istemci saati ve hedefi hiçbir zaman kullanılmaz.
* `Idempotency-Key` zorunludur; ağ yeniden denemeleri XP'yi iki kez vermez.
* Aynı kullanıcının eşzamanlı istekleri sıraya girer (`SELECT ... FOR UPDATE`); her istek tam bir kez uygulanır.
* Beklenmeyen hatalar yutulmaz; işlem geri alınır, çerçeve `500` döner.
* Kitap sayfa sayısı yalnızca sunucudaki katalogdan okunur.

---

## 6. Entegrasyon test senaryoları

Aynı senaryolar bellek içi depoda ve SQL deposunda (SQLite) çalışır.

| Senaryo | Test |
|---|---|
| Sözleşme örneği birebir (53 XP, 1.450, Level 4, %78,57, seri 8) | `service_scenarios.py::test_contract_example_is_reproduced_exactly` |
| Aynı gün ikinci okuma: ikinci bonus ve seri artışı yok | `test_second_reading_on_the_same_day_adds_no_second_bonus_or_streak` |
| Oturumları bölmek toplam XP'yi değiştirmez | `test_splitting_the_day_into_many_requests_gives_the_same_total_xp` |
| Tekrar isteği yeni XP vermez | `test_replay_returns_the_same_body_and_adds_nothing` |
| Aynı anahtar, farklı gövde → 409 | `test_same_key_with_another_payload_conflicts` |
| Eşzamanlı 8 istek: her biri tam bir kez | `test_concurrent_requests_are_each_applied_exactly_once` |
| Eşzamanlı aynı anahtar: bir kez uygulanır | `test_concurrent_replays_of_one_key_apply_once` |
| Her adımda hata → hiçbir şey yazılmaz | `test_a_failure_in_any_step_rolls_everything_back` |
| Kitap bitirme bonusu 1 kez; sonrasında 409 | `test_finishing_a_book_awards_the_bonus_once_and_blocks_more_logs` |
| Kitabı aşan sayfa → 422, veri değişmez | `test_pages_beyond_the_book_are_rejected_and_nothing_changes` |
| Freeze, sıfırlama, gece kuşu, saat dilimi | `test_missed_day_uses_the_freeze_and_is_recorded` ve diğerleri |
| 14 günlük senaryo: servis == bağımsız referans model | `test_gamification_integration.py::test_multi_day_scenario_matches_an_independent_reference_model` |
| Bellek ve SQL depoları rastgele senaryolarda aynı davranır | `test_repository_parity.py` |
| Migration ile test şeması aynı sütunlara sahip | `test_sql_schema_sync.py` |

---

## 7. Doğrulama durumu (dürüst not)

| Katman | Nasıl doğrulandı |
|---|---|
| Çekirdek kurallar, servis, bellek deposu, denetleyici | Tam test kapsamı (birim ve entegrasyon) |
| SQL deposu | **SQLite üzerinde gerçek SQL** (işlem, kilit, kısıtlar, rollback, eşzamanlılık) |
| PostgreSQL lehçesi (`%s`, `FOR UPDATE`, `CAST(... AS JSONB)`) | **Gerçek PostgreSQL 16 üzerinde doğrulandı** (PR #27 elle denemeleri ve `books-api-ci` PostgreSQL 16 iş akışı) |
| FastAPI sarmalayıcısı | `test_api_router.py` ve `test_gamification_wiring.py` ile CI'da doğrulanır |

**Not:** `db/migrations/005_gamification.sql` dosyası backend tarafındaki `0004_gamification` Alembic göçü ile şema eşleşme testine bağlıdır; bu dosyada yapılacak her değişiklik ilgili Alembic göçüyle birlikte güncellenmelidir.

---

## 8. Güncel durum: quiz XP'si, seri ve sıralama

Entegrasyon tamamlandı: servis `app/api/gamification.py` içinde uygulamanın veritabanına bağlanır (`build_service`, `build_read_service`) ve `app/main.py`'de kurulur. Web (`web/`) oyun verisini kendisi tutmaz ve hesaplamaz; XP, seri, rozet ve sıralama yalnızca backend'den gelir.

* **Quiz XP'si:** Quiz turu backend'de yürütülür (`/api/v1/quiz`, `docs/15`). Tur bitince `app/api/content.py` `GamificationService.record_quiz` çağırır; `quiz_id` olarak kitabın kimliği verilir. XP = doğru sayısı × `quiz_xp_per_correct` (5) ve **kitap başına bir kez** verilir (takım kararı K2); aynı kitabın sonraki turlarında `xp_gained = 0`, `xp_already_awarded = true` döner. Web'in eski `puan / 4` formülü kullanılmaz.
* **Seri:** Yalnızca okumayla (`POST /api/v1/reading-logs`) ilerler. Quiz seriyi etkilemez.
* **Okuma uçları:** `GET /api/v1/gamification/me` (üye oturumu; XP, seviye, seri, freeze, haftalık XP, rozetler) ve `GET /api/v1/leaderboard?period=weekly|all&page=&size=` (herkese açık).
* **Sıralama (takım kararı K4, `app/services/gamification/read_service.py`):**
  * `weekly`: haftalık XP ↓ → güncel seri ↓ → toplam XP ↓ → `user_id` ↑
  * `all`: toplam XP ↓ → güncel seri ↓ → `user_id` ↑

  "Güncel seri" profildeki değerle aynıdır (freeze kurallarıyla bugüne işlenmiş seri). Hafta, herkes için `Europe/Istanbul` saatinde pazartesi başlar.

Uçların sözleşmesi ve örnek yanıtlar: `docs/15_quiz_comments_gamification_api.md`.
