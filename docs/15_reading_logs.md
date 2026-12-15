# A2 — Reading Logs API Sözleşmesi

## 1. Amaç

Bu modül kullanıcıların okuma geçmişini görüntülemesini, kitap bazında ilerlemelerini takip etmesini ve okuma kayıtlarının kişisel raflarla senkronize edilmesini sağlar.

Okuma kaydı oluşturma işlemi mevcut gamification sistemi tarafından gerçekleştirilir.

**Yeni bir `reading_logs` tablosu oluşturulmayacaktır.**

## 2. Veri Kaynağı

Okuma geçmişi, mevcut `gamification_reading_events` tablosundan okunacaktır.

Kullanılacak başlıca alanlar:

- `id`
- `user_id`
- `book_id`
- `pages_read`
- `effective_date`
- `created_at`

Veritabanı erişimi için SQLAlchemy kullanılacaktır. SQLite ve PostgreSQL UUID uyumluluğu korunacaktır.

Gamification servisinin mevcut XP ve streak hesaplama mantığı değiştirilmeyecektir.

## 3. GET /api/v1/reading-logs

Oturum açmış kullanıcının okuma geçmişini listeler.

### Query parametreleri

| Parametre | Açıklama |
|---|---|
| `book_id` | İsteğe bağlı UUID filtresi |
| `limit` | Varsayılan 20, en fazla 100 |
| `offset` | Varsayılan 0 |

### Örnek yanıt

```json
{
  "items": [
    {
      "id": "00000000-0000-0000-0000-000000000001",
      "book_id": "00000000-0000-0000-0000-000000000002",
      "pages_read": 25,
      "effective_date": "2026-12-15",
      "created_at": "2026-12-15T12:00:00Z"
    }
  ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### İş kuralları

- Kullanıcı yalnızca kendi kayıtlarını görüntüleyebilir.
- Oturum bulunmuyorsa `401` döndürülür.
- Sıralama `created_at DESC, id DESC` şeklindedir.
- Geçersiz parametrelerde `422` döndürülür.
- Kayıt bulunmadığında boş `items` listesi döndürülür.

## 4. Kitap İlerlemesi

`GET /api/v1/users/me/books` yanıtındaki kitaplara okuma ilerlemesi eklenecektir.

Önerilen alanlar:

- `pages_read`: Kitap için toplam okunan sayfa.
- `progress_pct`: Kitabın tamamlanma yüzdesi.

İlerleme yüzdesi:

`progress_pct = min(100, pages_read / page_count * 100)`

`page_count` bilinmiyorsa veya geçerli değilse yüzde `null` olacaktır.

Okuma kaydı bulunmayan kitaplar için `pages_read = 0` döndürülür.

**Not:** Bu yanıt değişikliği ekip onayına tabidir.

## 5. Raf Entegrasyonu

Mevcut POST okuma kaydı işlemi başarılı olduğunda:

- Kitap rafta yoksa `reading` durumuna eklenir.
- Kitap `want` durumundaysa `reading` durumuna geçirilir.
- Kitap tamamlanmışsa `read` durumuna geçirilir.
- Tekrarlanan idempotent isteklerde aynı işlem tekrar uygulanmaz.
- Raf değişikliği ayrıca XP kazandırmaz.

Okuma kaydı ve raf güncellemesinin tutarlı gerçekleşmesi sağlanmalıdır. İşlem sınırları gamification entegrasyonuyla birlikte netleştirilecektir.

## 6. Kayıtların Değiştirilememesi

Okuma kayıtları XP, level ve streak hesaplamalarını etkilediği için kullanıcı tarafından güncellenemez veya silinemez.

Bu nedenle Reading Logs için PUT, PATCH ve DELETE endpoint'leri geliştirilmeyecektir.

## 7. Test Kapsamı

- Kimlik doğrulama
- Kullanıcılar arasında veri izolasyonu
- Kitap bazlı filtreleme
- Sayfalama ve sıralama
- Boş okuma geçmişi
- Toplam sayfa ve ilerleme yüzdesi
- Otomatik raf durum geçişleri
- Tekrarlanan isteklerde tutarlılık
- SQLite ve PostgreSQL uyumluluğu

## 8. Bağımlılıklar ve Açık Kararlar

A2 uygulaması, PR #25 (Reading Shelves) ve PR #29 (Gamification Wiring) birleştirildikten sonra geliştirilecektir.

Yeni veritabanı tablosu planlanmamaktadır.

Kodlamadan önce aşağıdaki noktalar ekip tarafından netleştirilmelidir:

- Raf listesine ilerleme alanlarının eklenmesi
- Okuma kaydı ile raf güncellemesinin transaction sınırları
- Tamamlanmış kitaplara sonradan kayıt gelmesi durumundaki davranış
- `docs/11` içindeki entegrasyon sorumluluğunun A2 olarak güncellenmesi