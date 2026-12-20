# BookReads Kitap Kataloğu — Veritabanı Şeması ve API Sözleşmesi

**Sorumlu:** Kitap API'si ve Veri Entegrasyonu (Beyza Taşpınar)
**Muhatap:** Web ekibi (Next.js arayüzü), Matematik/Gamification ekibi
**Durum:** Taslak — ekip incelemesini bekliyor
**İlgili belge:** `docs/04_database_schema_contract.md` (gamification; `book_id` ve `pages` bu katalogdan gelir)

---

## 1. Amaç ve Kapsam

Bu sözleşme, uygulamanın kitap kataloğunun PostgreSQL'de nasıl saklanacağını, FastAPI üzerinden nasıl sunulacağını ve Google Books API'den nasıl besleneceğini belirler.

**Alınan kararlar:**

| # | Karar |
|---|---|
| K1 | Kitap API'si **FastAPI** (Python) ile yazılır. |
| K2 | Kitabın kimliği **UUID**'dir. Okunur adresler için ayrıca benzersiz bir **slug** tutulur (`/kitaplar/1984`). |
| K3 | Veritabanı ve `users` tablosu Kitap API'si sorumlusundadır. |
| K4 | Web'deki içerik alanları (kısa tanıtım, özet, ana fikirler, kapak tasarımı) **kitap tablosunda** tutulur. |

**Kapsam dışı:** Okuma kaydı ve XP (bkz. `docs/04`), quiz soruları, yorumlar, arkadaşlık. Bu tablolar kitaba yalnızca `book_id` ile bağlanır.

---

## 2. PostgreSQL Tablosu: `books`

```sql
CREATE TABLE books (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    -- Okunur adres. Oluşturulduktan sonra DEĞİŞMEZ (paylaşılan bağlantılar bozulmasın).
    slug VARCHAR(80) NOT NULL UNIQUE
        CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),

    -- Bibliyografik bilgiler (Google Books'tan gelebilir, yönetici düzeltebilir)
    title VARCHAR(300) NOT NULL CHECK (length(trim(title)) > 0),
    subtitle VARCHAR(300) NULL,
    authors TEXT[] NOT NULL CHECK (cardinality(authors) >= 1),
    publisher VARCHAR(200) NULL,
    published_year SMALLINT NULL CHECK (published_year BETWEEN -800 AND 2100),
    language VARCHAR(10) NULL,                  -- BCP 47 / ISO 639-1, örn. 'tr', 'en'
    description TEXT NULL,                      -- yayıncı tanıtımı (Google'dan)
    page_count INTEGER NULL CHECK (page_count BETWEEN 1 AND 10000),
    page_count_verified BOOLEAN NOT NULL DEFAULT FALSE,
    isbn_13 CHAR(13) NULL UNIQUE CHECK (isbn_13 ~ '^97[89][0-9]{10}$'),
    isbn_10 CHAR(10) NULL CHECK (isbn_10 ~ '^[0-9]{9}[0-9X]$'),
    cover_url TEXT NULL CHECK (cover_url IS NULL OR cover_url LIKE 'https://%'),

    -- Kaynak
    source VARCHAR(20) NOT NULL CHECK (source IN ('manual', 'google_books')),
    google_books_id VARCHAR(32) NULL UNIQUE,
    google_synced_at TIMESTAMP WITH TIME ZONE NULL,

    -- Uygulama içeriği (K4) — ekibin yazdığı, Google'dan GELMEYEN alanlar
    category VARCHAR(40) NULL
        CHECK (category IN ('distopya', 'dunya-klasikleri', 'turk-edebiyati', 'ilham')),
    tagline VARCHAR(160) NULL,
    summary TEXT[] NOT NULL DEFAULT '{}' CHECK (cardinality(summary) <= 6),
    ideas JSONB NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(ideas) = 'array'),
    read_minutes SMALLINT NULL CHECK (read_minutes BETWEEN 1 AND 60),
    difficulty SMALLINT NULL CHECK (difficulty BETWEEN 1 AND 3),
    cover_color CHAR(7) NULL CHECK (cover_color ~ '^#[0-9a-fA-F]{6}$'),
    cover_ink CHAR(7) NULL CHECK (cover_ink ~ '^#[0-9a-fA-F]{6}$'),
    cover_pattern VARCHAR(10) NULL
        CHECK (cover_pattern IN ('grid', 'dots', 'circle', 'sun', 'arc', 'diag', 'stripes', 'wave')),

    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,

    -- Tek yönlü: Google'dan içe aktarılan kitabın kimliği zorunlu; elle eklenen
    -- kitap sonradan Google'a bağlanabilir ve 'manual' kalır (Bölüm 7).
    CONSTRAINT chk_google_source CHECK (
        source <> 'google_books' OR google_books_id IS NOT NULL
    )
);

CREATE INDEX idx_books_category ON books(category);
CREATE INDEX idx_books_title_lower ON books(lower(title));
```

**Notlar:**

* `ideas` öğeleri `{"title": string (≤60), "text": string (≤240)}` biçimindedir; en fazla 4 öğe. Bu kurallar uygulama katmanında (Pydantic) doğrulanır.
* `cover_ink` her `#RRGGBB` değerini kabul eder: web'deki başlangıç verisinde üç kitap `#1b1a3b` kullanıyor (Simyacı, Hayvan Çiftliği, Kürk Mantolu Madonna). Web yönetim formu şu an yalnızca `#ffffff` ve `#26213f` sunuyor.
* Kategoriler web'deki sabit listeyle aynıdır (`web/lib/categories.ts`). Yeni kategori, iki yerde birlikte eklenir. Google'ın kendi kategori adları kataloğa yazılmaz; içe aktarılan kitabın kategorisini yönetici seçer.
* `page_count` gamification için kritiktir. Google bu alanı boş ya da yanlış verebilir. Bu yüzden:
  * `page_count IS NULL` olan bir kitap için okuma kaydı açılamaz (bkz. Bölüm 6).
  * `page_count_verified`, sayfa sayısını yönetici onayladığında `TRUE` olur. Google'dan gelen değer başlangıçta doğrulanmamış sayılır.

### 2.1. Web'deki `Book` tipiyle eşleme

| Web (`web/lib/types.ts`) | `books` sütunu | Not |
|---|---|---|
| — | `id` | Yeni. Web bu alanı eklemeli. |
| `slug` | `slug` | Aynı |
| `title` | `title` | Aynı |
| `author` (tek metin) | `authors` (dizi) | Web'de `authors.join(", ")` ile gösterilir |
| `year` | `published_year` | |
| `category` | `category` | Aynı değerler |
| `pages` | `page_count` | |
| `readMinutes` | `read_minutes` | |
| `difficulty` | `difficulty` | |
| `color` / `ink` / `pattern` | `cover_color` / `cover_ink` / `cover_pattern` | Kapak görseli yoksa bu tasarım kullanılır |
| `tagline` | `tagline` | |
| `summary` | `summary` | Paragraf dizisi |
| `ideas` | `ideas` | |

API alan adları `docs/04` ile tutarlı olarak **snake_case**'tir. camelCase dönüşümü web istemcisinde yapılır.

---

## 3. REST Endpoint'leri

Tüm yollar `/api/v1` altındadır. Yanıtlar `application/json`'dur.

> Örneklerdeki UUID, Google kimliği, ISBN ve sayfa değerleri temsilidir.

### 3.1. `GET /api/v1/books`

Katalogdaki kitapları listeler.

| Parametre | Tür | Varsayılan | Kural |
|---|---|---|---|
| `category` | string | — | Bölüm 2'deki dört değerden biri |
| `limit` | int | 20 | 1–100 |
| `offset` | int | 0 | ≥ 0 |

**Yanıt (200):**

```json
{
  "items": [
    {
      "id": "b4a8e321-72fc-4cb3-911b-9a8c1f9b3e10",
      "slug": "1984",
      "title": "1984",
      "authors": ["George Orwell"],
      "published_year": 1949,
      "category": "distopya",
      "page_count": 350,
      "cover_url": null,
      "cover_color": "#4a3fe0",
      "cover_ink": "#ffffff",
      "cover_pattern": "grid",
      "tagline": "Her şeyi gören bir düzende bir adam düşünmeye cesaret eder."
    }
  ],
  "total": 8,
  "limit": 20,
  "offset": 0
}
```

Sıralama: `title` (Türkçe harf sırasıyla, büyük/küçük harf duyarsız).

### 3.2. `GET /api/v1/books/{id}`

Kitabın tüm alanlarını döner (Bölüm 2'deki tüm sütunlar; `google_synced_at` hariç).

`id` geçerli bir UUID değilse **422**, kitap yoksa **404 `book_not_found`**.

### 3.3. `GET /api/v1/books/by-slug/{slug}`

Web'in `/kitaplar/{slug}` sayfası içindir. Yanıt 3.2 ile aynıdır. Yoksa **404 `book_not_found`**.

### 3.4. `GET /api/v1/books/search`

Önce yerel katalogda, istenirse Google Books'ta arar.

| Parametre | Tür | Varsayılan | Kural |
|---|---|---|---|
| `q` | string | — | Zorunlu, 2–100 karakter (baştaki/sondaki boşluk atılır) |
| `source` | string | `local` | `local`, `google` veya `all` |
| `limit` | int | 10 | 1–40 (Google'ın tek istekteki üst sınırı 40) |

* **Yerel arama:** başlık ve yazarlarda, Türkçe büyük/küçük harf ve aksan farkı gözetmeden (`İ/i`, `I/ı` dahil) arar.
* **Google araması:** yalnızca `source` `google` veya `all` ise yapılır. `q` 10 veya 13 haneli geçerli bir ISBN ise `isbn:` sorgusu kullanılır.
* Katalogda zaten bulunan Google sonuçları (aynı `google_books_id` veya `isbn_13`), `in_catalog: true` ve kataloğdaki `id` ile döner; böylece aynı kitap iki kez eklenmez.

**Yanıt (200):**

```json
{
  "query": "orwell",
  "local": [
    { "id": "b4a8e321-72fc-4cb3-911b-9a8c1f9b3e10", "slug": "1984", "title": "1984", "authors": ["George Orwell"], "page_count": 350, "cover_url": null }
  ],
  "google": [
    {
      "google_books_id": "ORNEK_GOOGLE_ID",
      "title": "1984",
      "authors": ["George Orwell"],
      "published_year": 2013,
      "page_count": 352,
      "isbn_13": "9780000000002",
      "cover_url": "https://books.google.com/books/content?id=ORNEK_GOOGLE_ID&printsec=frontcover&img=1&zoom=1",
      "language": "en",
      "in_catalog": false,
      "catalog_id": null
    }
  ],
  "google_status": "ok"
}
```

`google_status`: `ok`, `skipped` (`source=local`), `unavailable` (Google'a ulaşılamadı), `quota_exceeded` veya `rate_limited` (istemcinin Google arama sınırı doldu; yanıtta `Retry-After` başlığı bulunur). **Google hatası yerel sonuçları engellemez**: yanıt yine 200'dür, yalnızca `google` boş ve `google_status` hata durumunu gösterir.

### 3.5. `POST /api/v1/books/import` (yönetici)

Google Books'taki bir kitabı kataloğa ekler.

**İstek** (ikisinden tam olarak biri):

```json
{ "google_books_id": "ORNEK_GOOGLE_ID", "category": "distopya" }
```

```json
{ "isbn": "9780000000002", "category": "distopya" }
```

`category` isteğe bağlıdır. Slug başlıktan üretilir (Bölüm 5).

**Yanıtlar:**

* **201** — eklendi; gövde 3.2 ile aynı.
* **409 `book_already_exists`** — kitap zaten katalogda; gövde `{"error": {...}, "book_id": "<mevcut id>"}`.
* **404 `external_book_not_found`** — Google'da bulunamadı.
* **502 `external_api_error`** / **503 `external_api_quota_exceeded`** — Google kaynaklı hata.

### 3.6. `POST /api/v1/books` ve `PATCH /api/v1/books/{id}` (yönetici)

Elle kitap ekleme (`source = 'manual'`) ve içerik düzenleme (özet, ana fikirler, kategori, kapak tasarımı, `page_count` düzeltmesi). `slug`, `id`, `source` ve `google_books_id` PATCH ile değiştirilemez. `page_count` yönetici tarafından girildiğinde `page_count_verified = TRUE` olur.

### 3.7. Hata gövdesi

```json
{ "error": { "code": "book_not_found", "message": "Kitap bulunamadı." } }
```

| HTTP | `code` |
|---|---|
| 401 / 403 | `unauthorized` / `forbidden` |
| 404 | `book_not_found`, `external_book_not_found` |
| 409 | `book_already_exists`, `slug_taken` |
| 422 | `validation_error` (FastAPI doğrulama ayrıntılarıyla) |
| 502 | `external_api_error` |
| 503 | `external_api_quota_exceeded` |

---

## 4. Google Books Entegrasyonu

**Kullanılan uçlar:**

* Arama: `GET https://www.googleapis.com/books/v1/volumes?q=<sorgu>&maxResults=<n>&printType=books`
* Tek kitap: `GET https://www.googleapis.com/books/v1/volumes/<google_books_id>`

**Alan eşlemesi (`volumeInfo` →  `books`):**

| Google | `books` | Dönüşüm |
|---|---|---|
| `id` | `google_books_id` | |
| `title` | `title` | |
| `subtitle` | `subtitle` | |
| `authors[]` | `authors` | Yoksa `["Bilinmeyen yazar"]` |
| `publisher` | `publisher` | |
| `publishedDate` | `published_year` | İlk 4 hane (`"2013-01-03"` → 2013) |
| `language` | `language` | |
| `description` | `description` | HTML etiketleri temizlenir |
| `pageCount` | `page_count` | 0, boş veya 10000'den büyükse `NULL` |
| `industryIdentifiers` (`ISBN_13` / `ISBN_10`) | `isbn_13` / `isbn_10` | Sağlama (checksum) doğrulanır; geçersizse `NULL` |
| `imageLinks.thumbnail` | `cover_url` | `http://` → `https://`; `&edge=curl` atılır |

**Kurallar:**

1. API anahtarı yalnızca `GOOGLE_BOOKS_API_KEY` ortam değişkeninden okunur. Repoya, loglara ve hata mesajlarına **yazılmaz**.
2. İstek zaman aşımı 5 saniyedir; ağ hatasında tek bir yeniden deneme yapılır, 429'da yeniden denenmez.
3. Arama sonuçları aynı sorgu için 24 saat önbellekte tutulur (kota koruması: Google'ın varsayılan günlük kotası sınırlıdır).
4. Google'dan gelen veri kataloğa **yalnızca** `import` ile yazılır; arama sonuçları kataloğu değiştirmez.
5. Testler gerçek ağ çağrısı yapmaz; kayıtlı örnek yanıtlar (`tests/test_books/fixtures/`) kullanılır.

---

## 5. Slug Üretimi

1. Başlık küçük harfe çevrilir; Türkçe harfler dönüştürülür: `ç→c, ğ→g, ı→i, İ→i, ö→o, ş→s, ü→u`.
2. Harf ve rakam dışındaki her şey `-` olur; art arda gelen `-` teke indirilir, baştaki ve sondaki atılır.
3. Üretilen slug en fazla 60 karakterdir (web yönetim formunun sınırı; kelime ortasında kesilmez). Elle verilen slug 80 karaktere kadar kabul edilir.
4. Çakışma varsa `-2`, `-3`, … eklenir.
5. Boş kalırsa (ör. yalnızca sembollerden oluşan başlık) `kitap-<id'nin ilk 8 hanesi>` kullanılır.

Örnek: `"Suç ve Ceza"` → `suc-ve-ceza`; `"İnce Memed"` → `ince-memed`.

---

## 6. Diğer Ekiplerle Arayüz

**Gamification (`docs/04`) için öneriler** — karar Matematik ekibindedir:

* `user_completed_books.book_id` için `REFERENCES books(id)` yabancı anahtarı eklenmesi.
* `book_pages` değerinin `books.page_count`'tan okunması; `page_count IS NULL` ise okuma kaydı isteğinin **422 `book_pages_unknown`** ile reddedilmesi.

**Web ekibi için:**

* Kitap listesi, detay ve arama bu API'den alınabilir; sayfa adresleri slug ile aynen kalır (`GET /books/by-slug/{slug}`).
* Sorular, yorumlar ve quiz kayıtları şu an `bookSlug` ile bağlı. Veritabanına geçişte bunların `book_id`'ye taşınması önerilir; slug kalıcı olduğundan geçiş süresince ikisi birlikte çalışabilir.

---

## 7. Mevcut Verinin Taşınması

* Web'deki 8 başlangıç kitabı (`web/lib/data/books.ts`) `source = 'manual'` olarak, slug'ları **değiştirilmeden** ve yeni UUID'lerle kataloğa aktarılır.

  > **Güncelleme (Aralık 2026):** Aktarım yapıldı. Kitaplar `app/db/seed/books.json`'a alındı ve `python -m app.scripts.seed_books` ile yüklenir. Web veriyi backend'den okumaya başlayınca `web/lib/data/books.ts` kaldırıldı; başlangıç verisinin tek kaynağı artık `app/db/seed/*.json` (bkz. `docs/08` Bölüm 4.4).
* Her kitap için Google Books'ta ISBN ile eşleşen kayıt aranır; bulunursa `google_books_id`, `isbn_13` ve `cover_url` eklenir. Mevcut içerik alanları (özet, ana fikirler vb.) **ezilmez**. `source` değeri `manual` olarak kalır; `source` kitabın kataloğa nasıl eklendiğini gösterir. Eşleştirme `python -m app.scripts.match_google` ile yapılır (bkz. `docs/08` Bölüm 4.3).
* Eşleştirme sonucu bir raporla ekibe sunulur; belirsiz eşleşmeler elle onaylanır.

---

## 8. Açık Konular

1. **Yönetici yetkisi:** `import`, `POST` ve `PATCH` uçları yönetici ister. Uygulandı: yönetici oturumu (`POST /api/v1/admin/login`, `users.role = 'admin'`) ya da sunucular arası işler için servis anahtarı (`BOOKS_ADMIN_TOKEN`). Ayrıntılar `docs/10`.
2. **Kitap silme:** Web panelinde kitap silinince soruları ve yorumları da siliniyor. Gamification kayıtları (`user_completed_books`) varken silme yerine "yayından kaldırma" (`is_published`) önerilir. Karar bekliyor.
3. **Web ile API'nin bağlanması:** Next.js uygulamasının veriyi bu API'den çekmeye ne zaman geçeceği web ekibiyle planlanacak.
4. **Hız sınırı:** Google'a giden aramalar (`source=google|all`) istemci IP'si başına dakikada 10, tüm istemciler için toplam dakikada 60 ile sınırlıdır (ortam değişkenleriyle değiştirilebilir, bkz. `docs/08`). Sınır aşılınca yerel sonuçlar yine döner. Değerler ekip incelemesine açıktır.
