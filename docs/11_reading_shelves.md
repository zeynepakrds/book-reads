# Reading Shelves API — Okuma Rafları

## 1. Amaç

BookReads kullanıcılarının kitapları kişisel okuma
raflarına ekleyebilmesini, okuma durumunu
değiştirebilmesini ve raflarından kaldırabilmesini
sağlamak.

## 2. Okuma Durumları

- want: Okumak istiyorum
- reading: Okuyorum
- read: Okudum

## 3. Veritabanı Tasarımı

Tablo adı: `user_books`

### Alanlar

| Alan | Açıklama |
|------|----------|
| user_id | Kitabı rafına ekleyen kullanıcının ID'si |
| book_id | Rafa eklenen kitabın ID'si |
| status | want, reading veya read |
| started_at | Kitabın okunmaya başlandığı tarih |
| finished_at | Kitabın bitirildiği tarih |
| created_at | Kaydın oluşturulduğu tarih |
| updated_at | Kaydın son güncellendiği tarih |

### Veri Tipleri

- `book_id`: UUID türündedir ve `books.id` alanına bağlanır.
- `user_id`: UUID türündedir ve `users.id` alanına bağlanır.
- `status`: Yalnızca `want`, `reading`, `read` değerlerini kabul eder.
- Tarih alanları: Saat dilimi bilgisi içeren datetime değerleridir.

### İlişkiler

- `user_id`, `users.id` alanına bağlıdır.
- `book_id`, `books.id` alanına bağlıdır.
- `(user_id, book_id)` birlikte birincil anahtardır.

### Silme Kuralları

- `user_id` → `users.id`: `ON DELETE CASCADE`
  Kullanıcı silinirse ona ait raf kayıtları da silinir.
- `book_id` → `books.id`: `ON DELETE RESTRICT`
  Kitabın bağlı raf kayıtları varsa katalogdan silinmesi engellenir.

### İş Kuralları

- Bir kullanıcı aynı kitabı rafına yalnızca bir kez ekleyebilir.
- Okuma durumu yalnızca `want`, `reading` veya `read` olabilir.
- `finished_at` yalnızca durum `read` olduğunda dolu olabilir.
- `finished_at`, `started_at` tarihinden önce olamaz.
- Raf durumunu değiştirmek tek başına XP kazandırmaz.


## 4. API Endpoint'leri

Tüm endpoint'ler kullanıcı girişi gerektirir.

### 4.1. Kullanıcının Kitaplarını Listeleme

GET /api/v1/users/me/books

Opsiyonel sorgu parametreleri:
- status: want, reading veya read
- limit: Varsayılan 20, geçerli aralık 1–100.
- offset: Varsayılan 0, sıfır veya pozitif tam sayı.

Yanıt:
- Kullanıcının rafındaki kitaplar döndürülür.
- Her kitap, docs/06'daki kitap kartı bilgilerini içerir.
- Kullanıcı yalnızca kendi rafını görebilir.

### 4.2. Kitabı Rafa Ekleme veya Durumunu Değiştirme

PUT /api/v1/users/me/books/{book_id}

Örnek istek:

```json
{
  "status": "reading"
}
```

Kurallar:
- Kitap katalogda bulunmalıdır.
- Kullanıcı yalnızca kendi rafını değiştirebilir.
- Aynı istek tekrar gönderilirse ikinci bir kayıt oluşmaz.
- Kitabı "read" durumuna geçirmek tek başına XP kazandırmaz.

### 4.3. Kitabı Raftan Kaldırma

DELETE /api/v1/users/me/books/{book_id}

Kurallar:
- Kullanıcı yalnızca kendi rafından kitap kaldırabilir.
- Başka kullanıcıların kayıtları etkilenmez.

## 5. API Yanıtları ve Hatalar


### GET /api/v1/users/me/books

Başarılı yanıt: 200 OK

- Kullanıcının kendi rafındaki kitaplar listelenir.
- `status` parametresi verilirse yalnızca ilgili durumdaki kitaplar döner.
- Kullanıcının rafı boşsa `items` boş liste olur.
- Yanıt `items`, `total`, `limit`, `offset` alanlarını içerir.
- Her öğe, `docs/06` kitap kartı alanlarına ek olarak
  `status`, `started_at`, `finished_at`, `updated_at` içerir.

Örnek yanıt:

```json
{
  "items": [
    {
      "id": "550e8400-e29b-41d4-a716-446655440000",
      "slug": "1984",
      "title": "1984",
      "authors": ["George Orwell"],
      "status": "reading",
      "started_at": "2026-12-13T10:00:00Z",
      "finished_at": null,
      "updated_at": "2026-12-13T10:00:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```


### PUT /api/v1/users/me/books/{book_id}

Başarılı yanıtlar:
- 201 Created: Kitap kullanıcının rafına ilk kez eklendi.
- 200 OK: Rafındaki mevcut kitabın durumu güncellendi.

Örnek yanıt:

```json
{
  "book_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "reading",
  "started_at": "2026-12-13T10:00:00Z",
  "finished_at": null
}
```

Aynı kitap tekrar aynı durumla gönderilirse yeni kayıt oluşturulmaz.

### DELETE /api/v1/users/me/books/{book_id}

Başarılı yanıt: 204 No Content

Yanıt gövdesi bulunmaz.

- Kitap kullanıcının rafında bulunmasa bile 204 döndürülür.
- DELETE işlemi tekrarlandığında hata oluşmaz.
- Başka kullanıcıların raf kayıtları etkilenmez.

### Hata Kodları

- 401 `unauthorized`: Geçerli üye oturumu bulunamadı.
- 404 `book_not_found`: Kitap katalogda bulunamadı.
- 422 `validation_error`: Geçersiz durum, UUID veya istek verisi.

Hata yanıtlarının biçimi `docs/06` ve `docs/10` ile aynıdır.


## 6. Tarih Alanlarının Davranışı

- `created_at`: Kayıt oluşturulduğunda otomatik atanır.
- `updated_at`: Kayıt oluşturulduğunda ve değiştirildiğinde güncellenir.
- `started_at`: Kitap `reading` durumuna geçtiğinde, boşsa otomatik atanır.
- `finished_at`: Kitap `read` durumuna geçtiğinde otomatik atanır.
- Kitap `read` durumundan çıkarılırsa `finished_at` temizlenir (`null`).
- Tarih alanları saat dilimi bilgisi içeren datetime türündedir.
- `started_at` ve `finished_at` birlikte doluysa `finished_at`, `started_at` tarihinden önce olamaz.
- Raf durumunu değiştirmek XP kazandırmaz.



## 7. Ekip Tarafından Netleştirilen Kararlar

- Kitap doğrudan `want` durumundan `read` durumuna geçerse
  `started_at` NULL kalır.
- Tarih kısıtı yalnızca iki alan da doluysa uygulanır:
  `started_at IS NULL OR finished_at >= started_at`.
- `read` durumundaki kitaba aynı PUT isteği tekrar gönderilirse
  `finished_at` ve `updated_at` değiştirilmez.
  API mevcut kaydı 200 OK ile döndürür.
- GET listesi varsayılan olarak `updated_at DESC` sıralanır.
  Eşitlik durumunda `book_id` ikinci sıralama anahtarıdır.
- Okuma kaydı eklendiğinde raf durumu A2 Reading Logs kapsamında
  otomatik güncellenecektir. Kitap rafta yoksa veya `want`
  durumundaysa `reading` durumuna geçer. Kitap tamamlandığında
  raf durumu `read` olur. Bu entegrasyon A1 ve gamification
  PR'larının dışında, A2 geliştirmesinde uygulanacaktır.
- Raf durumunu değiştirmek tek başına XP kazandırmaz.



## 8. Kimlik Doğrulama ve Yetkilendirme

- Tüm Reading Shelves endpoint'leri geçerli bir üye oturumu gerektirir.
- Oturum anahtarı `Authorization: Bearer <token>` başlığıyla gönderilir.
- `user_id`, istemciden alınmaz; doğrulanmış oturumdan belirlenir.
- Kullanıcı yalnızca kendi raf kayıtlarını listeleyebilir, ekleyebilir,
  güncelleyebilir veya silebilir.
- Yönetici oturumu, üye oturumu yerine kullanılamaz.
- Geçersiz, eksik veya süresi dolmuş oturumda
  `401 unauthorized` döndürülür.
- Hata yanıtları `docs/10` ile aynı JSON biçimini kullanır.

Örnek hata yanıtı:

```json
{
  "error": {
    "code": "unauthorized",
    "message": "Bu işlem için giriş yapmalısın."
  }
}
```