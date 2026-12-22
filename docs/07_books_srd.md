# BookReads — Kitap API'si ve Veri Entegrasyonu
# Yazılım Gereksinimleri Dokümanı (SRD)

**Sürüm:** 0.2
**Tarih:** 2026-12-10 (son güncelleme: 2026-12-22)
**Hazırlayan:** Beyza Taşpınar (Kitap API'si ve Veri Entegrasyonu)
**Durum:** Modül uygulandı (`docs/08`). Açık kalan konular Bölüm 8'dedir
**İlgili belgeler:** `docs/06_books_api_contract.md` (şema ve API sözleşmesi), `docs/04_database_schema_contract.md` (gamification)

---

## 1. Giriş

### 1.1. Amaç

Bu belge, BookReads uygulamasının **Kitap API'si ve Veri Entegrasyonu** modülünün ne yapması gerektiğini tanımlar. Geliştirme, test ve ekip incelemesi bu belgedeki gereksinimlere göre yapılır.

### 1.2. Kapsam

Modül şunlardan sorumludur:

* Kitap kataloğunun veritabanında saklanması,
* Kitapların listelenmesi, aranması ve detaylarının sunulması (REST API),
* Google Books API'den kitap bilgisi alınması ve kataloğa eklenmesi,
* Mevcut başlangıç verisinin kataloğa taşınması,
* Diğer modüllere güvenilir kitap kimliği (`book_id`) ve sayfa sayısı (`page_count`) sağlanması.

**Kapsam dışı** (başka ekip üyelerinin sorumluluğu; bu modülle yalnızca arayüz üzerinden bağlıdır):

* Web arayüzü ve sayfaları (Next.js),
* XP, seviye, streak ve okuma kaydı (gamification),
* Quiz soruları, yorumlar, arkadaşlık sistemi.

### 1.3. Tanımlar ve Kısaltmalar

| Terim | Anlam |
|---|---|
| Katalog | Uygulamanın kendi veritabanındaki kitap kayıtları (`books` tablosu) |
| Slug | Kitabın okunur adres parçası, örn. `suc-ve-ceza` |
| İçe aktarma | Google Books'taki bir kitabın kataloğa kaydedilmesi |
| Yönetici | Katalogda değişiklik yapma yetkisi olan kullanıcı |
| ISBN | Uluslararası Standart Kitap Numarası (10 veya 13 hane) |
| MoSCoW | Öncelik: **M**ust (zorunlu), **S**hould (olmalı), **C**ould (olabilir), **W**on't (bu sürümde yok) |

### 1.4. Referanslar

* `README.tr.md` — proje amacı ve önerilen teknolojiler
* `docs/04_database_schema_contract.md` — gamification veritabanı ve API sözleşmesi
* `docs/06_books_api_contract.md` — kitap kataloğu şeması ve API sözleşmesi
* Google Books API v1 belgeleri

---

## 2. Genel Tanım

### 2.1. Ürün Perspektifi

```
 ┌──────────────┐   REST/JSON   ┌────────────────────┐   HTTPS   ┌──────────────────┐
 │ Web (Next.js)│ ────────────▶ │  Kitap API'si       │ ────────▶ │ Google Books API │
 └──────────────┘               │  (FastAPI)          │           └──────────────────┘
                                │                     │
 ┌──────────────┐  book_id,     │                     │   SQL     ┌──────────────────┐
 │ Gamification │  page_count   │                     │ ────────▶ │ PostgreSQL       │
 │ (Python)     │ ◀──────────── │                     │           │ (books tablosu)  │
 └──────────────┘               └────────────────────┘           └──────────────────┘
```

### 2.2. Ürün İşlevleri (özet)

1. Kitapları listeleme ve kategoriye göre süzme
2. Kitap detayını kimlik (UUID) veya slug ile getirme
3. Yerel katalogda ve Google Books'ta kitap arama
4. Google Books'tan kitap içe aktarma
5. Yöneticinin kitap ekleme ve düzenleme yapması
6. Başlangıç verisinin kataloğa taşınması

### 2.3. Kullanıcı Sınıfları

| Sınıf | Açıklama | Yetki |
|---|---|---|
| Ziyaretçi | Giriş yapmamış kullanıcı | Listeleme, detay, yerel arama |
| Üye | Giriş yapmış kullanıcı | Ziyaretçi yetkileri + Google araması |
| Yönetici | Katalog sorumlusu | Tüm yetkiler + içe aktarma, ekleme, düzenleme |
| İç servisler | Web uygulaması, gamification | API üzerinden okuma |

### 2.4. Çalışma Ortamı

* Python 3.10–3.13 (mevcut CI ile aynı)
* FastAPI, Pydantic v2
* PostgreSQL 14 veya üstü
* Google Books API v1 (HTTPS)

### 2.5. Tasarım Kısıtları (alınmış kararlar)

| # | Kısıt |
|---|---|
| K1 | API FastAPI (Python) ile yazılır. |
| K2 | Kitap kimliği UUID'dir; okunur adresler için ayrıca benzersiz ve kalıcı bir slug tutulur. |
| K3 | Veritabanı ve `users` tablosu bu modülün sorumlusundadır. |
| K4 | Web'deki içerik alanları (tanıtım, özet, ana fikirler, kapak tasarımı) kitap tablosunda tutulur. |

### 2.6. Varsayımlar ve Bağımlılıklar

* Google Books API için bir API anahtarı alınacaktır (anahtarsız ortak kota yetersizdir; 2026-12-10'daki denemede 429 hatası alındı).
* Web uygulaması (`feature/ayrac-web`, `feature/arkadaslik`) ileride `main`'e birleştirilecektir.
* Yönetici yetkisinin FastAPI tarafında nasıl doğrulanacağı `users` tablosuyla birlikte belirlenecektir (Bölüm 8).

---

## 3. Fonksiyonel Gereksinimler

Her gereksinimin ayrıntılı istek/yanıt biçimi `docs/06_books_api_contract.md`'dedir.

### 3.1. Katalog Görüntüleme

| ID | Gereksinim | Öncelik | Kabul ölçütü |
|---|---|---|---|
| FR-01 | Sistem, katalogdaki kitapları sayfalı olarak listelemelidir. | M | `GET /books` `limit` (1–100) ve `offset` ile çalışır; `total` doğru döner. |
| FR-02 | Liste kategoriye göre süzülebilmelidir. | M | Geçersiz kategori 422 döner. |
| FR-03 | Sistem, kitap detayını UUID ile döndürmelidir. | M | Var olmayan UUID 404 `book_not_found`, geçersiz biçim 422 döner. |
| FR-04 | Sistem, kitap detayını slug ile döndürmelidir. | M | Web'deki `/kitaplar/{slug}` adresleri değişmeden çalışır. |
| FR-05 | Liste başlığa göre Türkçe harf sırasıyla sıralanmalıdır. | S | "Çalıkuşu", "Cemile"den sonra gelir. |

### 3.2. Arama

| ID | Gereksinim | Öncelik | Kabul ölçütü |
|---|---|---|---|
| FR-06 | Sistem, yerel katalogda başlık ve yazara göre arama yapmalıdır. | M | 2–100 karakter dışındaki sorgular 422 döner. |
| FR-07 | Yerel arama Türkçe büyük/küçük harf ve aksan farkını gözetmemelidir. | M | "ince memed", "İNCE MEMED" ve "Ince Memed" aynı sonucu verir. |
| FR-08 | Sistem, istenirse Google Books'ta da arama yapmalıdır (`source=google/all`). | M | Google sonuçları ayrı listede döner. |
| FR-09 | Sorgu geçerli bir ISBN ise Google araması ISBN ile yapılmalıdır. | S | 10 ve 13 haneli ISBN tanınır, sağlama haneleri doğrulanır. |
| FR-10 | Katalogda zaten bulunan Google sonuçları işaretlenmelidir. | M | `in_catalog: true` ve katalogdaki `id` döner. |
| FR-11 | Google'a ulaşılamaması yerel sonuçları engellememelidir. | M | Yanıt 200'dür; `google_status` hatayı belirtir. |

### 3.3. Google Books Entegrasyonu ve İçe Aktarma

| ID | Gereksinim | Öncelik | Kabul ölçütü |
|---|---|---|---|
| FR-12 | Yönetici, bir kitabı Google kimliği veya ISBN ile kataloğa ekleyebilmelidir. | M | Başarılı içe aktarma 201 ve yeni kaydı döner. |
| FR-13 | Aynı kitap iki kez eklenmemelidir. | M | Aynı `google_books_id` veya `isbn_13` için 409 `book_already_exists` ve mevcut `id` döner. |
| FR-14 | Google verisi sözleşmedeki eşleme tablosuna göre dönüştürülmelidir. | M | Yayın yılı, ISBN, kapak adresi (https) ve açıklama (HTML'siz) doğru dönüşür. |
| FR-15 | Geçersiz veya eksik sayfa sayısı `NULL` olarak saklanmalıdır. | M | 0, boş veya 10000 üstü değerler kaydedilmez. |
| FR-16 | İçe aktarılan kitap için başlıktan benzersiz bir slug üretilmelidir. | M | "Suç ve Ceza" → `suc-ve-ceza`; çakışmada `-2` eklenir. |
| FR-17 | Arama sonuçları kataloğu değiştirmemelidir. | M | Kataloğa yalnızca içe aktarma ve yönetici işlemleri yazar. |

### 3.4. Katalog Yönetimi

| ID | Gereksinim | Öncelik | Kabul ölçütü |
|---|---|---|---|
| FR-18 | Yönetici, Google'a bağlı olmadan elle kitap ekleyebilmelidir. | S | `source = 'manual'` olarak kaydedilir. |
| FR-19 | Yönetici, içerik alanlarını ve sayfa sayısını düzenleyebilmelidir. | M | `id`, `slug`, `source`, `google_books_id` değiştirilemez. |
| FR-20 | Yöneticinin girdiği sayfa sayısı "doğrulanmış" sayılmalıdır. | S | `page_count_verified = TRUE` olur. |
| FR-21 | Yönetici olmayan kullanıcılar yazma işlemi yapamamalıdır. | M | 401/403 döner, kayıt değişmez. |

### 3.5. Veri Taşıma

| ID | Gereksinim | Öncelik | Kabul ölçütü |
|---|---|---|---|
| FR-22 | Web'deki 8 başlangıç kitabı kataloğa taşınmalıdır. | M | Slug'lar ve içerik alanları aynen korunur, her kitaba UUID verilir. |
| FR-23 | Taşınan kitaplar Google Books kayıtlarıyla eşleştirilmelidir. | S | Eşleşenlere `google_books_id`, `isbn_13`, `cover_url` eklenir; içerik ezilmez. |
| FR-24 | Eşleştirme sonucu raporlanmalıdır. | S | Belirsiz eşleşmeler elle onaya sunulur. |
| FR-25 | Taşıma betiği tekrar çalıştırıldığında kopya kayıt oluşturmamalıdır. | M | İkinci çalıştırma katalogu değiştirmez. |

### 3.6. Diğer Modüllere Sağlanan Veri

| ID | Gereksinim | Öncelik | Kabul ölçütü |
|---|---|---|---|
| FR-26 | Her kitabın değişmeyen bir UUID'si olmalıdır. | M | Gamification `book_id` olarak bu değeri kullanabilir. |
| FR-27 | Sayfa sayısı bilinmeyen kitaplar ayırt edilebilmelidir. | M | `page_count` `NULL` döner; gamification bu durumda okuma kaydını reddedebilir. |

---

## 4. Dış Arayüz Gereksinimleri

| ID | Arayüz | Gereksinim |
|---|---|---|
| IR-01 | REST API | Tüm uçlar `/api/v1` altında, JSON, snake_case alan adlarıyla sunulur. |
| IR-02 | REST API | Hatalar `{"error": {"code", "message"}}` biçiminde döner. |
| IR-03 | REST API | FastAPI'nin ürettiği OpenAPI belgesi (`/docs`) erişilebilir olur. |
| IR-04 | Google Books | Yalnızca `volumes` (arama) ve `volumes/{id}` (tek kitap) uçları kullanılır. |
| IR-05 | PostgreSQL | Şema, `docs/06` Bölüm 2'deki `books` tablosuna uyar; değişiklikler migration ile yapılır. |
| IR-06 | Web | Web'deki `Book` tipiyle alan eşlemesi `docs/06` Bölüm 2.1'e göre yapılır. |

---

## 5. Fonksiyonel Olmayan Gereksinimler

### 5.1. Performans

| ID | Gereksinim |
|---|---|
| NFR-01 | Yerel listeleme, detay ve arama istekleri, 10.000 kitaplık bir katalogda %95 oranında 300 ms altında yanıt verir. |
| NFR-02 | Google Books'a yapılan her istek en fazla 5 saniye bekler. |
| NFR-03 | Aynı Google araması 24 saat içinde tekrar Google'a gönderilmez (önbellek). |

### 5.2. Güvenilirlik

| ID | Gereksinim |
|---|---|
| NFR-04 | Google Books erişilemez olduğunda yerel işlemler etkilenmeden çalışır. |
| NFR-05 | Ağ hatasında tek bir yeniden deneme yapılır; 429 (kota) yanıtında yeniden denenmez. |
| NFR-06 | İçe aktarma ve düzenleme işlemleri tek transaction içinde yapılır; yarım kayıt oluşmaz. |

### 5.3. Güvenlik

| ID | Gereksinim |
|---|---|
| NFR-07 | Google API anahtarı yalnızca ortam değişkeninden okunur; repoya, loglara ve hata mesajlarına yazılmaz. |
| NFR-08 | Tüm girdiler Pydantic ile doğrulanır; veritabanı sorguları parametreli yapılır. |
| NFR-09 | Yazma uçları yalnızca yöneticiye açıktır. |
| NFR-10 | Google'dan gelen metinler (açıklama vb.) HTML etiketlerinden arındırılarak saklanır. |
| NFR-11 | Arama ucunda istek hızı sınırı uygulanır (değeri Bölüm 8'de belirlenecek). |

### 5.4. Bakım Kolaylığı ve Test

| ID | Gereksinim |
|---|---|
| NFR-12 | Google istemcisi, alan dönüşümü ve slug üretimi FastAPI'den bağımsız modüller olarak yazılır (gamification'daki yapıyla uyumlu). |
| NFR-13 | Testler gerçek ağ çağrısı yapmaz; kayıtlı Google yanıtları kullanılır. |
| NFR-14 | Modülün test kapsamı en az %90'dır ve testler CI'da çalışır. |
| NFR-15 | Kod `ruff` denetiminden geçer (mevcut CI kuralları). |

### 5.5. Kullanılabilirlik ve Uyumluluk

| ID | Gereksinim |
|---|---|
| NFR-16 | Hata mesajları Türkçedir; hata kodları İngilizce ve sabittir. |
| NFR-17 | Google Books verisi gösterilirken Google'ın kullanım koşulları ve atıf kurallarına uyulur (koşullar uygulama öncesinde kontrol edilecek). |

---

## 6. Veri Gereksinimleri

* Veri modeli: `docs/06_books_api_contract.md` Bölüm 2 (`books` tablosu).
* Slug oluşturulduktan sonra değişmez.
* `isbn_13` ve `google_books_id` katalog içinde benzersizdir.
* Kitap silinmesi, gamification kayıtlarıyla çakışacağı için bu sürümde tanımlanmamıştır (Bölüm 8).

---

## 7. İzlenebilirlik

| Gereksinimler | Geliştirme aşaması | Doğrulama |
|---|---|---|
| — (şema ve sözleşme) | Aşama 1: Veri sözleşmesi | Ekip incelemesi (PR) |
| FR-09, FR-14, FR-15, FR-16, NFR-02, NFR-03, NFR-05, NFR-07, NFR-10, NFR-12, NFR-13 | Aşama 2: Google Books istemcisi | Birim testleri (kayıtlı yanıtlar) |
| FR-01–FR-08, FR-10–FR-13, FR-17–FR-21, IR-01–IR-03, NFR-08, NFR-09, NFR-11, NFR-16 | Aşama 3: API uçları | Uç testleri (FastAPI test istemcisi) |
| FR-22–FR-27, IR-05, IR-06, NFR-01, NFR-06 | Aşama 4: Veritabanı ve veri taşıma | Taşıma testi, performans ölçümü |
| NFR-14, NFR-15, NFR-17 | Aşama 5: Entegrasyon ve teslim | CI, son kontrol |

---

## 8. Açık Konular

| # | Konu | Etkilediği gereksinim | Kimle | Durum |
|---|---|---|---|---|
| A1 | FastAPI'de yönetici yetkisinin doğrulanma yöntemi (ortak oturum, servis anahtarı, JWT) | FR-12, FR-18–FR-21, NFR-09 | Web ekibi | Uygulandı: yönetici oturumu ya da servis anahtarı (`docs/10`) |
| A2 | Kitap silme yerine "yayından kaldırma" | Bölüm 6 | Web ve gamification ekipleri | Kısmen: kullanımdaki kitap silinemez (`409 book_in_use`); yayından kaldırma yok, karar bekliyor |
| A3 | Arama ucu için hız sınırı değeri | NFR-11 | Ekip | Uygulandı: Google araması için istemci başına 10, toplam 60 istek/dakika; değerler ayarlanabilir |
| A4 | Üye olmayanların Google aramasına erişimi (kota) | FR-08 | Ekip | Uygulandı: üye olmayanlar da arayabilir, kota A3'teki sınırla korunur |
| A5 | Web'in veriyi bu API'den almaya geçiş zamanı | IR-06 | Web ekibi | Tamamlandı (`docs/08` Bölüm 4.2) |
| A6 | Google Books kullanım koşulları ve atıf gereklilikleri | NFR-17 | — | Açık: henüz kontrol edilmedi |
