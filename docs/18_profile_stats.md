# A5 — Profil Özeti ve Okuma İstatistikleri API Sözleşmesi

**Durum:** Taslak — ekip onayı bekliyor
**Paket:** A — Okuma takibi ve oyunlaştırma verisi
**Bağımlılıklar:** A1, A2, A3, A4 ve arkadaşlık sistemi (B4)

## 1. Amaç

A5, BookReads üyelerinin XP, seviye, seri, rozet ve okuma istatistiklerini FastAPI üzerinden sunar.

Bu özellik mevcut oyunlaştırma hesaplamalarını yeniden yazmaz. Hazır `GamificationReadService` ve veritabanı tablolarını kullanır.

Kapsam:

- Üyenin kendi oyunlaştırma profilini görüntülemesi.
- Okunan kitap ve sayfa istatistiklerini görüntülemesi.
- Kitap kategorilerine göre dağılımı görüntülemesi.
- Son 12 haftalık okuma ilerlemesini görüntülemesi.
- Başka bir üyenin sınırlı profil özetini görüntülemesi.

## 2. Mevcut altyapı

Aşağıdaki endpoint zaten bulunmaktadır:

`GET /api/v1/gamification/me`

Bu endpoint `GamificationReadService.profile()` metodunu çağırır ve şu bilgileri döndürür:

- Toplam XP ve haftalık XP.
- Mevcut seviye, sonraki seviyeye kalan XP ve ilerleme yüzdesi.
- Mevcut ve en uzun seri.
- Seri dondurma kredisi.
- Günlük okunan sayfa ve günlük hedef.
- Tamamlanan kitap ve quiz sayısı.
- Toplam okunan sayfa.
- Rozetler ve rozet ilerlemeleri.

A5 bu hesaplamaları değiştirmez.

## 3. API endpoint'leri

### 3.1. Kendi oyunlaştırma profilim

**Endpoint:** `GET /api/v1/users/me/gamification`

**Yetki:** Üye oturumu zorunlu.

Devir planındaki adresi desteklemek için mevcut `/api/v1/gamification/me` endpoint'ine uyumlu bir alternatif adres önerilir.

Her iki adres aynı servisi kullanmalı ve aynı yanıtı döndürmelidir. Mevcut endpoint geriye dönük uyumluluk amacıyla korunmalıdır.

**Örnek yanıt (kısaltılmış):**

```json
{
  "user_id": "11111111-1111-4111-8111-111111111111",
  "total_xp": 1250,
  "weekly_xp": 180,
  "level": {
    "current": 5,
    "current_level_xp": 1000,
    "next_level_xp": 1500,
    "xp_to_next_level": 250,
    "progress_pct": 50
  },
  "streak": {
    "current": 7,
    "longest": 12,
    "freeze_credits": 2
  },
  "stats": {
    "books_completed": 8,
    "total_pages_read": 2100,
    "quizzes_completed": 15
  },
  "badges": []
}
```

Bu yanıt yalnızca alanların örnek görünümüdür; gerçek endpoint mevcut `profile()` metodunun bütün alanlarını döndürmeye devam eder. Sayısal değerler temsili olup hesaplama kurallarını tanımlamaz.

Seviye unvanları backend tarafından hesaplanmaz; istemci mevcut seviye değerine göre unvanı eşler.

### 3.2. Kendi okuma istatistiklerim

**Endpoint:** `GET /api/v1/users/me/stats`

**Yetki:** Üye oturumu zorunlu.

**Yanıt alanları:**

| Alan | Tip | Açıklama |
|---|---|---|
| `books_completed` | integer | Tamamlanan benzersiz kitap sayısı |
| `total_pages_read` | integer | Toplam kaydedilmiş okuma sayfası |
| `category_distribution` | array | Kategori bazında tamamlanan kitap dağılımı |
| `weekly_pages` | array | Son 12 haftanın okunan sayfa toplamları |

**Örnek yanıt:**

```json
{
  "books_completed": 8,
  "total_pages_read": 2100,
  "category_distribution": [
    {
      "category": "distopya",
      "books_completed": 3
    },
    {
      "category": "dunya-klasikleri",
      "books_completed": 5
    }
  ],
  "weekly_pages": [
    {
      "week_start": "2026-10-05",
      "pages_read": 100
    },
    {
      "week_start": "2026-10-12",
      "pages_read": 150
    }
  ]
}
```

Örnek haftalık dizi kısaltılmıştır. Gerçek yanıtta 12 hafta bulunur.

#### 3.2.1. Tamamlanan kitap sayısı

Tamamlanan kitap sayısı oyunlaştırma servisinin mevcut `books_completed` hesabıyla tutarlı olmalıdır.

Aynı kitabın tekrar okunması, tamamlanan benzersiz kitap sayısını artırmamalıdır.

#### 3.2.2. Toplam okunan sayfa

Toplam sayfa sayısı mevcut oyunlaştırma profilindeki `total_pages_read` hesabıyla aynı sonucu vermelidir.

Yalnızca geçerli okuma olayları sayılmalıdır. Aynı `idempotency_key` ile tekrarlanan istekler yeni sayfa olarak hesaplanmamalıdır.

#### 3.2.3. Kategori dağılımı

Veri kaynağı: `user_completed_books` ve `books.category`.

Tamamlanan kitaplar `user_completed_books` tablosundan `book_id` ile `books` tablosuna bağlanır. Bu sayede kategori dağılımı, mevcut oyunlaştırma profilinin `books_completed` hesabıyla tutarlı kalır. Tekrarlanan okuma olayları aynı kitabı birden fazla kez saydırmaz.

**Önerilen hesaplama:** Tamamlanan benzersiz kitaplar kategorilerine göre gruplanır.

- Her tamamlanan kitap yalnızca bir kez sayılır.
- `category = NULL` olan kitaplar `uncategorized` grubuna alınır.
- Sonuçlar kitap sayısı azalan sırada döndürülür; eşitlikte kategori koduna göre sıralanır.
- Tamamlanan kitabı olmayan üyelerde boş dizi döndürülür.

Kategori dağılımı tamamlanan **benzersiz kitap sayısına** dayanır; okunan sayfa miktarına göre ağırlıklandırılmaz. Bu tercih ekip incelemesinde uygun bulunmuştur.

#### 3.2.4. Son 12 haftalık okuma

Veri kaynağı: `gamification_reading_events`.

Kullanılacak alanlar:

- `user_id`
- `effective_date`
- `pages_read`

**Önerilen hesaplama:**

- Haftalar pazartesi başlar.
- Kullanıcının `user_gamification.timezone` değeri ve `GamificationReadService.profile()` tarafından kullanılan tarih/hafta kuralları esas alınır.
- Kullanıcının yerel saat dilimine göre mevcut hafta ve önceki 11 hafta gösterilir; dönen güncel `week_start`, profil yanıtındaki `week_start` ile aynı olmalıdır.
- Farklı saat dilimleri ve yıl/hafta geçişleri test edilir.
- Her haftanın başlangıcı ISO `YYYY-MM-DD` biçiminde verilir.
- Her okuma kaydı yalnızca kendi `effective_date` tarihinin ait olduğu haftaya eklenir.
- Okuma olmayan haftalarda `pages_read: 0` döndürülür.
- Haftalar eskiden yeniye sıralanır.
- Henüz tamamlanmamış mevcut hafta da diziye dahildir.

`weekly_pages`, okuma gününü ifade eden `gamification_reading_events.effective_date` üzerinden gruplanır. Buna karşılık profildeki `weekly_xp`, `week_start_utc` sınırına göre `created_at` üzerinden hesaplanır. Gece yarısına veya hafta sınırına yakın kayıtlarda haftalık sayfa ve XP farklı haftalara düşebilir; bu fark bilinçlidir.

Hiç okuma yapmamış üye için `books_completed: 0`, `total_pages_read: 0`, boş `category_distribution` ve `pages_read: 0` içeren **tam 12** haftalık kayıt döndürülür. `user_gamification` satırı bulunmayan yeni üyenin mevcut servis tarafından sağlanan varsayılan durumu kullanılır; bu durum 404 değildir.

Böylece web tarafında ek tarih hesaplamasına gerek kalmadan grafik çizilebilir.

### 3.3. Başka bir üyenin profil özeti

**Endpoint:** `GET /api/v1/users/{username}/summary`

**Yetki:** Üye oturumu zorunlu.

**Erişim kuralı:** Başka bir üyenin özetini yalnızca `friendships.status == "accepted"` olan arkadaşı görebilir. Kullanıcı kendi `username` değeriyle istek yaparsa arkadaşlık kontrolü gerekmeksizin kendi sınırlı özetini görebilir.

- Her istekte geçerli üye oturumu aranır.
- Arkadaş olmayan veya taraflardan biri diğerini engellemiş olan kullanıcılara özet verilmez.
- Bulunamayan, pasif (`users.is_active = false`) veya erişim izni olmayan hedefler için aynı `404 profile_not_found` yanıtı döndürülür. Böylece özet ucunda arkadaşlık/engel durumu ifşa edilmez.
- Kullanıcının kendi kullanıcı adıyla yaptığı istekte aynı sınırlı özet döner; pasif hesaplarda aktif üye oturumu şartı ve hedefin aktiflik denetimi korunur.
- E-posta, oturum, güvenlik bilgileri veya kişisel okuma kaydı ayrıntıları döndürülmez.

İlişki kontrolü mevcut `friendships` tablosuyla yapılır; yeni arkadaşlık modeli oluşturulmaz. `accepted` olmayan ilişki ve engelleme durumları tek 404 yanıtında birleşir.

**Örnek yanıt:**

```json
{
  "username": "kitapsever",
  "total_xp": 1250,
  "level": 5,
  "current_streak": 7,
  "books_completed": 8,
  "badges": [
    {
      "code": "example_badge",
      "title": "Örnek rozet"
    }
  ]
}
```

Örnek rozet kodu ve değerler temsilidir. Arkadaş özetindeki `badges` dizisi yalnızca **kazanılmış** rozetleri içerir; her rozet nesnesinde yalnızca `code` ve `title` bulunur. `earned`, ilerleme, hedef ve kazanılmamış rozet bilgileri paylaşılmaz.

Özetteki `current_streak`, saklanan ham sütundan doğrudan alınmaz: oyunlaştırma servisinin `_current_streak()`/`settled_streak()` hesabıyla hedef kullanıcının saat dilimine göre güncel seri bulunur. `level`, saklanan `current_level` yerine `calculate_level(total_xp)` üzerinden hesaplanır. Böylece arkadaş özeti, kişisel profil ve liderlik tablosu tutarlı kalır.

**Paylaşılmaması gereken alanlar:**

- E-posta adresi.
- Parola veya parola özeti.
- Oturum bilgileri ve oturum anahtarları.
- Yönetici yetkileri.
- Özel okuma kayıtlarının ayrıntıları.
- Kullanıcının güvenlik bilgileri.

Arkadaşlık durumu mevcut `friendships` tablosundan kontrol edilir. Yeni bir arkadaşlık tablosu oluşturulmaz.

Arkadaş olmayan kullanıcılar için herkese açık bir alt özet sunulmaz. Hedef kullanıcının var olup olmadığına ve ilişki durumuna bakılmaksızın yetkisiz sorgular aynı `404 profile_not_found` hatasını verir.

## 4. Veritabanı kaynakları

| Tablo | Kullanım |
|---|---|
| `users` | Kullanıcı kimliği ve kullanıcı adı |
| `user_gamification` | XP, seviye, seri durumuna ait veriler |
| `gamification_reading_events` | Okuma sayfaları ve tarihler |
| `user_completed_books` | Tamamlanan benzersiz kitap sayısı ve kategori dağılımı |
| `books` | Kitap kategorileri |
| `friendships` | Arkadaşlık ve engelleme kontrolü |

İlk tasarımda yeni tablo veya Alembic göçü planlanmamaktadır.

Yeni istatistik sorgularının mevcut SQLite ve PostgreSQL tablolarıyla çalışması zorunludur.

## 5. Hata yanıtları

Bütün hata yanıtları mevcut API hata sözleşmesine uyar:

```json
{
  "error": {
    "code": "error_code",
    "message": "Türkçe hata açıklaması."
  }
}
```

| HTTP | Kod | Durum |
|---|---|---|
| 401 | `unauthorized` | Geçerli üye oturumu yok |
| 404 | `profile_not_found` | Arkadaş profili bulunamadı veya erişim izni yok |

Hiç okuma kaydı bulunmaması veya yeni üyenin `user_gamification` kaydının henüz oluşmamış olması 404 değildir. `GET /api/v1/users/me/stats` bu durumda sıfır değerlerle ve 12 boş hafta girdisiyle `200 OK` döndürür. Arkadaş özetindeki `404 profile_not_found`, ilişki/engel durumunu açığa çıkarmamak için ortak hata yanıtıdır.

## 6. Web entegrasyonu

Mevcut web profil alanları ile backend karşılıkları:

| Web alanı | Backend karşılığı |
|---|---|
| `xp` | `total_xp` |
| `weeklyXp` | `weekly_xp` |
| `streak` | `streak.current` |
| `badges` | Kazanılmış rozetlerin kodları: `badges.filter(b => b.earned).map(b => b.code)` |
| `quizzesCompleted` | `stats.quizzes_completed` |

Backend rozetleri `code`, `title`, `description`, `earned` ve ilerleme alanlarını içeren nesneler olarak döndürür. Web `ClientAccount.badges` alanı ise `string[]` biçimindedir. Görsel `Badge` nesnelerine dönüştürmek için mevcut `web/lib/data/badges.ts` içindeki `toBadge()` kullanılır; yeni rozet görünüm kuralı backend'e eklenmez.

Bu eşleme A5'e ait olduğundan bu sözleşmede tutulur; `docs/11_reading_shelves.md` dosyasına taşınmaz. Web entegrasyonunda `ClientAccount` alanlarıyla uyumluluğu doğrulanır.

Web ekibiyle koordinasyon dışında `web/` dosyaları A5 kapsamında değiştirilmez.

## 7. Test ve kabul kriterleri

A5'in tamamlanması için:

1. Oturumsuz kullanıcıların özel endpoint'lere erişimi reddedilir.
2. Her kullanıcı yalnızca kendi özel okuma istatistiklerini görebilir.
3. Yeni gamification adresi mevcut endpoint ile aynı profil yanıtını üretir.
4. Toplam kitap ve sayfa değerleri mevcut oyunlaştırma profiliyle tutarlıdır.
5. Aynı kitabın tamamlanması benzersiz kitap sayısını iki kez artırmaz.
6. Tekrarlanan idempotent okuma istekleri haftalık sayfa toplamını artırmaz.
7. Kategori dağılımı ve `NULL` kategori durumu doğru hesaplanır.
8. Haftalık istatistikler tam 12 eleman içerir.
9. Okuma yapılmayan haftalar sıfır döner; hiç okuma yapmamış yeni üyeye `200 OK`, sıfır kitap/sayfa, boş kategori listesi ve `pages_read: 0` olan 12 hafta döndürülür.
10. Yıl ve hafta geçişlerinde tarihler doğru hesaplanır.
11. Arkadaşlık, engelleme ve pasif hesap izinleri uygulanır; kullanıcı kendi kullanıcı adıyla kendi sınırlı özetini görebilir.
12. Arkadaş özetinde yalnızca kazanılmış rozetlerin `code` ve `title` alanları yer alır; seviye ve güncel seri oyunlaştırma motorundan hesaplanır.
13. SQLite ve PostgreSQL testleri geçer.
14. Yeni kod için en az %90 test kapsamı sağlanır.
15. Mevcut A4 oyunlaştırma davranışı bozulmaz.

## 8. İncelemede netleşen kararlar

Beyza'nın PR #42 incelemesi doğrultusunda uygulama için şu tercihler kayda geçirilmiştir:

- `/users/me/gamification`, mevcut `/gamification/me` handler'ının alternatif adresi olacak; aynı servis ve yanıt korunacak.
- Kategori dağılımı tamamlanan benzersiz kitap sayısına dayanacak; `NULL` kategori `uncategorized` olacak.
- Haftalık sayfa grafiği kullanıcının mevcut haftasını ve önceki 11 haftayı kapsayacak; okuma günü için `effective_date` kullanılacak. Haftalık XP'nin `created_at` ile hesaplanmasından doğan sınır farkı belgelenmiştir.
- Başka kullanıcı özetleri yalnızca kabul edilmiş arkadaşlara açılacak; bulunamayan, pasif, engellemiş veya arkadaş olmayan hedefler için aynı `404 profile_not_found` dönecek. Kullanıcı kendi sınırlı özetini görebilecek.
- Arkadaş özetinde yalnızca kazanılmış rozetlerin `code` ve `title` alanları paylaşılacak.
- Web `ClientAccount` eşleme notları A5 sözleşmesinde kalacak.

Bu maddeler review yorumlarına göre güncellendi; nihai onay ve uygulama PR'ı ayrı aşamalardır.
