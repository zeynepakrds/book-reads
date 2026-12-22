# Kitap API'si — Kurulum, Kullanım ve Entegrasyon

**Sorumlu:** Kitap API'si ve Veri Entegrasyonu (Beyza Taşpınar)
**Muhatap:** Web ekibi, Gamification ekibi
**Uyguladığı belgeler:** `docs/06_books_api_contract.md` (sözleşme), `docs/07_books_srd.md` (gereksinimler)
**Durum:** v0.1.0. Web uygulaması (`web/`) bütün verisini bu API'den okur ve yazar; kendi veri deposu yoktur.

---

## 1. Ne var?

| Parça | Yer | Açıklama |
|---|---|---|
| Çekirdek | `app/core/books/` | Slug, ISBN, Türkçe metin (arama/sıralama), Google Books istemcisi. FastAPI'ye ve veritabanına bağlı değil. |
| Veritabanı | `app/db/`, `migrations/` | `books` tablosu (SQLAlchemy 2 + Alembic). Üretim: PostgreSQL. |
| İş mantığı | `app/services/books.py` | Listeleme, arama, ekleme, içe aktarma, güncelleme. |
| HTTP | `app/api/`, `app/main.py` | FastAPI uçları, hata gövdeleri, yönetici doğrulaması. |
| Başlangıç verisi | `app/scripts/seed_books.py`, `app/db/seed/books.json` | 8 başlangıç kitabını slug'ları korunarak yükler. Sorular ve örnek yorumlar için `app/scripts/seed_content.py` (`docs/15`). |
| Google eşleştirmesi | `app/services/google_matching.py`, `app/scripts/match_google.py` | Katalogdaki kitapları Google kayıtlarıyla eşleştirir; yalnızca ISBN, Google kimliği ve kapak adresi yazılır. |
| Üyelik | `app/core/auth/`, `app/services/auth.py`, `app/api/auth.py`, `app/scripts/users.py` | `users` ve `user_sessions` tabloları, kayıt/giriş/oturum uçları, yönetici rolü, web'den üye aktarma. Ayrıntılar: `docs/10`. |
| Okuma kaydı bağlantısı | `app/api/gamification.py`, `migrations/versions/0004_gamification.py` | Oyunlaştırma ekibinin `POST /api/v1/reading-logs` ucunu uygulamaya bağlar: oyunlaştırma tabloları (Alembic), üye oturumundan kimlik, uygulamanın veritabanı bağlantısı, üye başına hız sınırı. Kurallar ve uç: `docs/04`, `docs/12`. |
| Testler | `tests/test_books/` | 324 test (üyelik ve okuma kaydı bağlantısı dahil). Google'a gerçek istek atılmaz. |
| CI | `.github/workflows/books-api-ci.yml` | Ruff, SQLite (Python 3.10/3.12/3.13) ve PostgreSQL 16. |

Oyunlaştırma kodu (`app/core/gamification/`, `app/services/gamification/`, `app/api/v1/`, `db/migrations/005_gamification.sql`, `tests/test_gamification/`, `gamification-ci.yml`) değiştirilmedi.

---

## 2. Yerelde çalıştırma

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
python -m pip install -r requirements-dev.txt

cp .env.example .env              # değerleri doldurun; .env repoya eklenmez
alembic upgrade head              # tüm tabloları oluşturur (kitap, üyelik, oyunlaştırma)
python -m app.scripts.seed_books  # 8 başlangıç kitabını ekler (tekrar çalıştırılabilir)
uvicorn app.main:app --reload     # http://127.0.0.1:8000/docs
```

`DATABASE_URL` verilmezse `./bookreads-dev.db` (SQLite) kullanılır. PostgreSQL için:
`DATABASE_URL=postgresql+psycopg://kullanici:parola@localhost:5432/bookreads`

Not: `.env` dosyası otomatik okunmaz. Değişkenleri kabukta tanımlayın ya da `uvicorn --env-file .env` kullanın.

Testler:

```bash
python -m pytest tests/test_books                       # SQLite
TEST_DATABASE_URL=postgresql+psycopg://... python -m pytest tests/test_books  # PostgreSQL
```

### CI bağımlılık kilidi (`requirements-ci.lock`)

Books API, Gamification ve SonarCloud CI'ları paketleri `requirements-ci.lock` dosyasından kurar (`friends-ci.yml` şimdilik doğrudan `requirements-dev.txt` kullanıyor). Dosyada her paketin sürümü ve hash değeri sabittir; `--require-hashes` nedeniyle kilitte olmayan ya da hash'i tutmayan paket kurulmaz. `requirements.txt` ya da `requirements-dev.txt` değişince kilidi yeniden üretin ve aynı commit'e ekleyin:

```bash
python -m pip install uv
python -m uv pip compile requirements-dev.txt --universal --python-version 3.10 --generate-hashes --no-header -o requirements-ci.lock
```

* Dosyayı elle düzenlemeyin. Komut, dosyanın başındaki açıklama satırlarını siler; commit'ten önce geri ekleyin.
* Komut, kilitteki sürümleri gereksinimlere uydukları sürece korur. Hepsini yükseltmek için `--upgrade`, tek paketi yükseltmek için `--upgrade-package <ad>` ekleyin.
* `--python-version 3.10`, CI'daki en eski Python sürümüdür. En eski sürüm değişirse bu değeri de değiştirin.
* Kilidi yerelde denemek için temiz bir sanal ortamda: `python -m pip install --only-binary :all: --require-hashes -r requirements-ci.lock`

### Ortam değişkenleri

| Değişken | Zorunlu | Açıklama |
|---|---|---|
| `DATABASE_URL` | Üretimde evet | SQLAlchemy adresi |
| `GOOGLE_BOOKS_API_KEY` | Önerilir | Yoksa anahtarsız ortak kota kullanılır (sık sık 429 verir) |
| `BOOKS_ADMIN_TOKEN` | Hayır | Sunucular arası işler (betikler, CI) için servis anahtarı. Boşsa servis anahtarıyla giriş kapalıdır; yönetici oturumu (`users.role = 'admin'`) yine çalışır |
| `CORS_ORIGINS` | Hayır | Tarayıcı doğrudan çağıracaksa, ör. `http://localhost:3000` |
| `GOOGLE_SEARCH_PER_MINUTE` | Hayır | İstemci IP'si başına dakikalık Google arama sınırı (varsayılan 10, `0` kapatır) |
| `GOOGLE_SEARCH_GLOBAL_PER_MINUTE` | Hayır | Tüm istemciler için toplam dakikalık sınır (varsayılan 60, `0` kapatır) |
| `READING_LOGS_PER_MINUTE` | Hayır | `POST /api/v1/reading-logs` için üye başına dakikalık sınır (varsayılan 30, `0` kapatır) |
| `TRUSTED_PROXIES` | Next.js sunucudan çağırıyorsa evet | `X-Forwarded-For` başlığına güvenilecek adresler/ağlar (varsayılan `127.0.0.1,::1`) |

Gizli değerler yalnızca ortam değişkenindedir. Repoya, loglara ve hata mesajlarına yazılmaz.

---

## 3. Uçlar (özet)

Tüm ayrıntılar: `docs/06` Bölüm 3 ve çalışan sunucuda `/docs` (OpenAPI).

| Yöntem | Yol | Yetki | Açıklama |
|---|---|---|---|
| GET | `/api/v1/books?category=&limit=&offset=` | — | Liste (Türk alfabesine göre başlık sırası) |
| GET | `/api/v1/books/{id}` | — | Tek kitap (UUID) |
| GET | `/api/v1/books/by-slug/{slug}` | — | Tek kitap (web'in `/kitaplar/{slug}` sayfası) |
| GET | `/api/v1/books/search?q=&source=local\|google\|all&limit=` | — | Yerel + Google araması |
| POST | `/api/v1/books/import` | Yönetici | Google Books'tan içe aktar (`google_books_id` ya da `isbn`) |
| POST | `/api/v1/books` | Yönetici | Elle ekle |
| PATCH | `/api/v1/books/{id}` | Yönetici | Kısmi güncelle |
| GET | `/health` | — | Sağlık ve veritabanı durumu |

Üyelik uçları (`/api/v1/auth`, `/api/v1/users/me`, `/api/v1/admin`) için bkz. `docs/10`.

**Okuma kaydı:** `POST /api/v1/reading-logs` (üye oturumu ve `Idempotency-Key` başlığı zorunlu; gövde `{"book_id", "pages_read"}`). Yanıt ve kurallar oyunlaştırma ekibinindir: `docs/04` ve `docs/12`. Bu taraftaki bağlantı:

- Kullanıcı kimliği yalnızca üye oturumundan gelir; yönetici oturumu ve `BOOKS_ADMIN_TOKEN` bu uca erişemez (401).
- Üye başına dakikada en fazla `READING_LOGS_PER_MINUTE` istek; aşılınca `429 too_many_attempts` ve `Retry-After`.
- Tablolar `alembic upgrade head` ile kurulur (`0004_gamification`). `db/migrations/005_gamification.sql` ile aynı kaldığı testle denetlenir; SQL dosyası değişirse göç de güncellenmelidir.
- Tarayıcı doğrudan çağırıyorsa CORS `Idempotency-Key` başlığına izin verir; `Retry-After` ve `Idempotent-Replayed` yanıt başlıkları okunabilir.
- SQLite'ta (yerel geliştirme, testler) UUID'ler farklı saklandığı için bağlantı katmanında çevrilir; PostgreSQL'de bağlantı olduğu gibi kullanılır.

Yönetici istekleri `Authorization: Bearer <anahtar>` başlığını taşır: yönetici oturumu (`POST /api/v1/admin/login`) ya da sunucular arası işler için `BOOKS_ADMIN_TOKEN`.

**Arama hız sınırı:** Google'a giden aramalar (`source=google` veya `all`) sınırlıdır. Sınır aşılınca yanıt yine 200'dür: yerel sonuçlar gelir, `google` boştur, `google_status` `rate_limited` olur ve `Retry-After` başlığı kaç saniye beklemek gerektiğini söyler. Yerel aramalar ve yönetici anahtarıyla gelen istekler sınırlanmaz.

Next.js sunucusu API'yi kendi adına çağırıyorsa, her kullanıcı aynı IP'den geliyormuş gibi görünür. Bunu önlemek için Next.js kullanıcının IP'sini `X-Forwarded-For` başlığında göndermeli ve Next.js sunucusunun adresi `TRUSTED_PROXIES`'e eklenmelidir. Güvenilir olmayan bir kaynaktan gelen `X-Forwarded-For` başlığı yok sayılır; böylece sahte başlıkla sınır atlatılamaz. Sınır sayaçları bellekte tutulur. Birden çok sunucu süreci çalışırsa her süreç kendi sayacını tutar; o durumda paylaşılan bir depo (Redis vb.) gerekir.

Hata gövdesi her uçta aynıdır:

```json
{ "error": { "code": "book_not_found", "message": "Kitap bulunamadı." } }
```

---

## 4. Web ekibi için

### 4.1. `Book` tipine eşleme

API snake_case döner. Web bu dönüşümü kendisi yapar:

* `web/lib/server/api.ts`: backend istemcisi (yalnızca sunucuda çalışır). Adres `BACKEND_URL`'den gelir; oturum anahtarı httpOnly çerezden `Authorization: Bearer` olarak, ziyaretçinin IP'si `X-Forwarded-For` ile iletilir. Hata gövdesi (`error.code`, `error.details`) burada okunur.
* `web/lib/server/content.ts`: `BackendBook` tipi ve `toBook()` dönüşümü; `getBooks()` listeyi `GET /api/v1/books` ile 100'lük sayfalarla, `getBook(slug)` tek kitabı `GET /api/v1/books/by-slug/{slug}` ile okur. Sorular, yorumlar ve arama da bu dosyadadır.
* `web/lib/server/admin.ts`: yönetim panelinin kitap ekleme (`POST /api/v1/books`), düzenleme (`PATCH /api/v1/books/{id}`) ve Google'dan aktarma (`POST /api/v1/books/import`) çağrıları; hepsi yönetici oturumu çereziyle yapılır.

Google'dan içe aktarılan kitaplarda kategori, özet, ana fikirler ve kapak tasarımı **boş** gelir. `toBook()` boş alanlara varsayılan değer verir (kategori `dunya-klasikleri`, kapak rengi `#5b4cf0`, yazı rengi `#ffffff`, desen `grid`, okuma süresi 5 dk, zorluk 2); yönetici bunları panelden (`PATCH`) doldurabilir.

### 4.2. Geçiş durumu

Önerilen geçiş tamamlandı:

1. Kitap listesi ve detay sayfası API'den okunur (`GET /books`, `GET /books/by-slug/{slug}`). Slug'lar değişmediği için adresler aynı kaldı.
2. Yönetim panelindeki kitap ekleme/düzenleme API'ye gider (`POST`, `PATCH`). Next.js sunucusu `BOOKS_ADMIN_TOKEN` kullanmaz; yöneticinin kendi oturumunu (`POST /api/v1/admin/login`, `docs/10`) httpOnly çerezde tutar ve onu iletir. Kitap silme `DELETE /api/v1/admin/books/{id}` ile yapılır (`docs/15`).
3. Panelde "Google'dan ekle" var (`GET /books/search?source=google`, `POST /books/import`).
4. Sorular, yorumlar ve quiz turları veritabanında `book_id` ile bağlıdır (`0006_quiz_and_comments`); API'de kitaba slug (`book_slug`) ile başvurulur (`docs/15`).

### 4.3. Google eşleştirmesi

```bash
python -m app.scripts.match_google                     # rapor, veritabanına yazmaz
python -m app.scripts.match_google --report rapor.md   # raporu dosyaya da yazar
python -m app.scripts.match_google --apply             # yalnızca "kesin" eşleşmeleri yazar
python -m app.scripts.match_google --apply --approve sefiller=GOOGLE_ID   # belirsiz olanı onayla
```

* **Kesin:** başlık birebir aynı, yazar aynı, ISBN-13 var ve aday başka bir kitapta kullanılmıyor (puan ≥ 85).
* **Belirsiz:** rapor adayları ve her biri için hazır `--approve` komutunu listeler; yönetici doğru baskıyı seçer.
* Yazılan alanlar yalnızca **boş** olanlardır: `google_books_id`, `isbn_13`, `isbn_10`, `cover_url`, (boşsa) `page_count`. Başlık, özet, ana fikirler, kategori ve kapak tasarımı değişmez; `source` `manual` kalır.
* Kota dolarsa betik durur ve 2 koduyla çıkar; tekrar çalıştırıldığında zaten bağlı kitapları atlar.

### 4.4. Başlangıç verisi ve web ile uyum

Başlangıç verisinin tek kaynağı `app/db/seed/*.json` dosyalarıdır: `books.json` (`python -m app.scripts.seed_books`), `quiz_questions.json` ve `comments.json` (`python -m app.scripts.seed_content`). Web'de başlangıç verisi yoktur; değişiklik yalnızca bu JSON dosyalarında yapılır. (İlk sürümleri web'in eski örnek veri dosyalarından üretilmişti; web veriyi backend'den okumaya başlayınca o dosyalar ve onlarla karşılaştırma testi kaldırıldı.)

Kategori ve kapak deseni listeleri hâlâ iki tarafta tanımlıdır: `tests/test_books/test_seed_and_migrations.py::test_categories_and_patterns_match_web` bunları `web/lib/types.ts` ile karşılaştırır; biri değişirse CI kırmızıya döner.

---

## 5. Gamification ekibi için

* `book_id` kaynağı: `books.id` (UUID). `user_completed_books.book_id` için `REFERENCES books(id)` artık eklenebilir (`docs/06` Bölüm 6 önerisi).
* `book_pages` için `books.page_count` kullanılmalı. Değer `NULL` olabilir (Google bazı kitaplarda vermiyor). `page_count_verified = false` ise sayı Google'dan gelmiş, henüz onaylanmamıştır.
* 8 başlangıç kitabının sayfa sayıları ekip tarafından girildiği için `page_count_verified = true`.

---

## 6. Sözleşmeden (docs/06) farklar ve açık konular

### 6.1. Uygulamada netleşen farklar

| Konu | docs/06 | Uygulama | Gerekçe |
|---|---|---|---|
| `cover_ink` | Yalnızca `#ffffff`, `#26213f` | Her `#RRGGBB` | Web tohum verisinde 3 kitap `#1b1a3b` kullanıyor (Simyacı, Hayvan Çiftliği, Kürk Mantolu Madonna). Kısıt korunursa bu kitaplar taşınamaz. Web yönetim formu da yalnızca 2 rengi kabul ediyor; bu kitaplar panelden düzenlenirse renk değişir. Web ekibine bildirilecek. |
| Otomatik slug uzunluğu | En fazla 80 | Üretilen slug en fazla 60, kabul edilen en fazla 80 | Web yönetim formunun sınırı 60 |
| Liste öğesi | Örnekte 12 alan | `read_minutes` ve `difficulty` eklendi | Kitap kartları bu alanları gösteriyor |
| Google arama sonucu | — | `subtitle` ve `publisher` eklendi | Yöneticinin doğru baskıyı seçmesi için |
| Ek sütunlar | — | `title_sort`, `search_text` (API'de görünmez) | Türk alfabesine göre sıralama ve İ/ı duyarsız arama, veritabanından bağımsız |
| `ideas` sınırı | Uygulama katmanında | Ayrıca PostgreSQL'de `jsonb_array_length(ideas) <= 4` | Çift koruma |
| Yönetici yetkisi | Açık konu | Yönetici oturumu (`users.role = 'admin'`) ya da servis anahtarı (`BOOKS_ADMIN_TOKEN`) | `docs/09` D2, `docs/10` |
| Kitap silme | Uç yok | `DELETE /api/v1/admin/books/{id}`; okuma ya da raf kaydı olan kitap silinmez (`409 book_in_use`), soruları, yorumları ve quiz turları birlikte silinir | Web panelinde silme vardı; XP geçmişi korunur (`docs/15`) |
| `source` ↔ `google_books_id` | İki yönlü eşitlik | Tek yönlü (göç `0002`) | Elle eklenen kitaplar Google'a bağlanabilsin diye (Bölüm 7); `source` kökeni gösterir |

### 6.2. Hâlâ açık

1. **Yönetici yetkisi:** Uygulandı (`docs/10`): yönetici oturumu + servis anahtarı. D1/D2'ye ekip itirazı bekleniyor.
2. **Kitap silme:** Uygulandı: `DELETE /api/v1/admin/books/{id}`, okuma/raf kaydı olan kitapta `409 book_in_use` (6.1). "Yayından kaldırma" (`is_published`) hâlâ yok.
3. **Eksik içerikli kitaplar:** Web şimdilik bu kitapları varsayılan kapak ve kategoriyle gösteriyor (4.1). Listeden gizlenip gizlenmeyeceği hâlâ açık.
4. **Arama hız sınırı:** Uygulandı (istemci başına 10, toplam 60 istek/dakika). Değerlerin uygunluğu ekip incelemesine açık.
5. **Google eşleştirmesi:** Betik hazır (Bölüm 4.3). 8 başlangıç kitabı için gerçek çalıştırma API anahtarı gelince yapılacak; belirsiz eşleşmeler yönetici onayı bekleyecek.
6. **Google Books kullanım koşulları:** Atıf gereksinimi kontrol edilecek.
