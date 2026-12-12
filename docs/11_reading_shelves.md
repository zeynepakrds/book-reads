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

Opsiyonel sorgu parametresi:
- status: want, reading veya read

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

- Kullanıcının rafındaki kitaplar listelenir.
- `status` parametresi verilirse yalnızca o durumdaki kitaplar döner.
- Kullanıcının rafı boşsa boş liste döner.

### PUT /api/v1/users/me/books/{book_id}

Başarılı yanıt: 200 OK

Örnek yanıt:

```json
{
  "book_id": "550e8400-e29b-41d4-a716-446655440000",
  "status": "reading",
  "started_at": null,
  "finished_at": null
}
```

Aynı kitap tekrar aynı durumla gönderilirse yeni kayıt oluşturulmaz.

### DELETE /api/v1/users/me/books/{book_id}

Başarılı yanıt: 204 No Content

Yanıt gövdesi bulunmaz.

### Hata Kodları

- 401 Unauthorized: Kullanıcı giriş yapmamış.
- 404 Not Found: Kitap katalogda bulunamadı.
- 422 Unprocessable Entity: Geçersiz okuma durumu veya veri.

## 6. Tarih Alanlarının Davranışı

- `created_at`: Kayıt ilk oluşturulduğunda otomatik atanır.
- `updated_at`: Kayıt oluşturulduğunda ve güncellendiğinde yenilenir.
- `started_at`: Kullanıcının kitabı okumaya başladığı tarihi tutar.
- `finished_at`: Kullanıcının kitabı bitirdiği tarihi tutar.
- Tarih alanları saat dilimi bilgisi içeren datetime türündedir.
- `finished_at`, `started_at` tarihinden önce olamaz.

Not: `started_at` ve `finished_at` alanlarının otomatik atanma
ve temizlenme kuralları ekip incelemesinde kesinleştirilecektir.

## 7. Ekip İncelemesinde Netleştirilecek Konular

- `started_at` ve `finished_at` alanları durum
  değişikliklerinde otomatik atanacak mı?
- Kullanıcı rafında bulunmayan bir kitabı DELETE
  isteğiyle kaldırmaya çalışırsa 204 mü, 404 mü dönecek?
- GET yanıtının tam JSON yapısı mevcut kitap API
  sözleşmesiyle uyumlu olacak şekilde belirlenecek.
- Yetkilendirme ve hata yanıtları mevcut auth API
  sözleşmesiyle karşılaştırılacak.
- GET liste yanıtında `items`, `total`, `limit`, `offset`
  yapısının kullanılması önerilir (`docs/06` ile uyum için).
  Sayfalama davranışı ekip onayında kesinleştirilecektir.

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
    "message": "Oturum gerekli."
  }
}
```