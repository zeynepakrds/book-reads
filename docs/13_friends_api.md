# Arkadaşlık API'si (friends)

Bu belge, arkadaşlık modülünün sunucu tarafı sözleşmesidir. Web uygulamasındaki
`web/lib/server/friends.ts` dosyasında dosya tabanlı olarak çalışan arkadaşlık
sistemi, aynı kurallarla FastAPI ve PostgreSQL üzerine taşınır.

Hata gövdesi docs/06 Bölüm 3.7 ile aynıdır:

```json
{ "error": { "code": "friend_request_not_found", "message": "İstek bulunamadı." } }
```

## 1. Neden taşınıyor?

Web tarafındaki arkadaşlık verisi `data/ayrac-db.json` dosyasında tutuluyordu.
Bunun üç sorunu vardı:

1. Veri gerçek veritabanında değildi; aynı anda iki sunucu çalıştırılamıyordu.
2. Kurallar (sınırlar, yetki kontrolleri) yalnızca web katmanında vardı; başka
   bir istemci (mobil, yönetim paneli) aynı kuralları tekrar yazmak zorundaydı.
3. Arkadaşlık verisi kullanıcı tablosuyla aynı veritabanında olmadığı için
   yabancı anahtar kısıtı kurulamıyordu; silinen bir kullanıcının arkadaşlık
   kayıtları ortada kalıyordu.

Taşıma sonrası kurallar tek yerde (`app/core/friends`, `app/services/friends.py`),
veri tek veritabanında ve kısıtlar veritabanı seviyesinde uygulanır.

> **Güncelleme (Aralık 2026):** Taşıma tamamlandı. Web'in arkadaşlık verisi artık
> backend'den gelir: `web/lib/server/friends.ts` dosya tabanlı depo değil,
> `/api/v1/friends` uçlarının istemcisidir. Arkadaşların XP/seri bilgisi ve son
> hareketleri `GET /api/v1/friends/activity` ile gelir (`docs/15`). Eski
> `data/ayrac-db.json` dosyasındaki kabul edilmiş ve bekleyen istekler
> `python -m app.scripts.import_web_data` ile taşındı (bkz. `docs/10` Bölüm 5).

## 2. Veri modeli

Tablo: `friendships`. **Her kullanıcı çifti için tek satır** tutulur.

| Sütun | Tip | Açıklama |
|---|---|---|
| `id` | uuid | Birincil anahtar |
| `user_low_id` | uuid | Çiftin küçük kimliği (`users.id`) |
| `user_high_id` | uuid | Çiftin büyük kimliği (`users.id`) |
| `requester_id` | uuid | İsteği gönderen taraf |
| `status` | text | `pending`, `accepted` ya da `blocked` |
| `blocked_by_id` | uuid \| null | Engelleyen taraf (yalnızca `blocked` iken dolu) |
| `created_at` | timestamptz | İsteğin gönderildiği an |
| `responded_at` | timestamptz \| null | Kabul ya da engelleme anı |

Kimlikler her zaman sıralı yazılır (`user_low_id < user_high_id`). Böylece
A→B ve B→A iki ayrı satır olarak açılamaz; bu, veritabanı kısıtıyla garanti
edilir, uygulama koduna bırakılmaz.

Veritabanı kısıtları:

- `uq_friendships_pair`: `(user_low_id, user_high_id)` benzersiz.
- `chk_friendships_order`: `user_low_id < user_high_id`.
- `chk_friendships_status`: `status` üç değerden biri.
- `chk_friendships_requester`: `requester_id` çiftin iki üyesinden biri.
- `chk_friendships_blocked_by`: `blocked_by_id` ancak ve ancak `status = 'blocked'`
  iken doludur ve çiftin bir üyesidir.
- `chk_friendships_responded`: `pending` iken `responded_at` boştur.
- Kullanıcı silinince kayıtlar da silinir (`ON DELETE CASCADE`).

## 3. Kurallar

| Kural | Değer |
|---|---|
| En fazla arkadaş | 200 |
| En fazla bekleyen giden istek | 30 |
| Saatte en fazla istek gönderme (üye başına) | 20 |
| Arama: en az / en çok karakter | 2 / 20 |
| Arama: en çok sonuç | 8 |

- Karşılıklı istek: A→B beklerken B→A gönderilirse istek **otomatik kabul** edilir.
- İsteği yalnızca **alan** taraf kabul ya da reddedebilir; yalnızca **gönderen**
  geri çekebilir.
- Reddedilen, geri çekilen ve bitirilen kayıt **silinir** (geçmiş tutulmaz).
- Engelleme çiftin satırını `blocked` yapar: varsa arkadaşlık ve bekleyen istek
  düşer. Engel kalkana kadar iki taraf da istek gönderemez.
- Engeli yalnızca **engelleyen** taraf kaldırabilir. Engellenen okurun hesabı
  sonradan pasifleşse de engel kaldırılabilir.
- Engellenen tarafa engelden söz edilmez: isteği ya da engelleme denemesi,
  engeli anmayan genel bir mesajla reddedilir (bkz. Bölüm 5). Engel tamamen
  gizlenemez; `request_blocked` kodunu gören taraf durumu tahmin edebilir.
- **Bilinen sınır:** çift için tek satır tutulduğundan aynı anda tek engel
  olabilir. Seni engellemiş bir okuru ayrıca engelleyemezsin; o engelini
  kaldırırsa yeniden denemen gerekir.
- 200 arkadaş sınırı **yaklaşıktır**: aynı anda gelen iki kabul sınırı bir
  aşabilir. Kilit maliyetine değmeyeceği için böyle bırakıldı.
- Saatlik istek sınırı, var olmayan kullanıcı adlarına yapılan denemeleri de
  sayar; böylece kullanıcı adı taraması da yavaşlar. Sayaç sunucu belleğindedir:
  yeniden başlatınca sıfırlanır, birden çok süreçte her süreç kendi sayar.
- Pasif (`is_active = false`) kullanıcılar aramada çıkmaz ve istek alamaz.
- Hiçbir yanıt e-posta, iç kimlik ya da şifre özeti döndürmez. İşlemler
  arkadaşlık kaydının kimliğiyle (`friendship_id`) yapılır.

## 4. Uçlar

Hepsi üye oturumu ister (`Authorization: Bearer <anahtar>`); oturum yoksa `401`.

| Yöntem | Yol | İş |
|---|---|---|
| `GET` | `/api/v1/friends` | Arkadaşlar, gelen ve giden istekler |
| `GET` | `/api/v1/friends/search?q=` | Kullanıcı adına göre arama + ilişki durumu |
| `POST` | `/api/v1/friends/requests` | İstek gönder (`{"username": "..."}`) |
| `POST` | `/api/v1/friends/requests/{id}/accept` | Gelen isteği kabul et |
| `POST` | `/api/v1/friends/requests/{id}/decline` | Gelen isteği reddet |
| `DELETE` | `/api/v1/friends/requests/{id}` | Gönderdiğin isteği geri çek |
| `DELETE` | `/api/v1/friends/{id}` | Arkadaşlıktan çık |
| `GET` | `/api/v1/friends/blocks` | Engellediklerin |
| `POST` | `/api/v1/friends/blocks` | Engelle (`{"username": "..."}`) |
| `DELETE` | `/api/v1/friends/blocks/{username}` | Engeli kaldır |

### 4.1 `GET /api/v1/friends`

```json
{
  "friends": [
    { "friendship_id": "...", "username": "ayse", "display_name": "Ayşe",
      "avatar_color": "#e9c46a", "avatar_icon": "kedi",
      "since": "2026-12-01T10:00:00Z" }
  ],
  "incoming": [
    { "friendship_id": "...", "username": "mert", "display_name": "Mert",
      "avatar_color": "#2a9d8f", "avatar_icon": "kus",
      "created_at": "2026-12-10T08:30:00Z" }
  ],
  "outgoing": []
}
```

Sıralama: arkadaşlar görünen ada göre; istekler en yeniden eskiye.

Oyun verisi (XP, seri, rozet) bu uçta **yoktur**. Web'deki arkadaş kartlarında
görünen XP ve seri bilgisi gamification uçlarından (docs/04) alınır; iki modülün
birbirine bağlanmaması için burada tekrarlanmaz.

### 4.2 `GET /api/v1/friends/search?q=`

`q` kullanıcı adının başıyla eşleşir (küçük harfe çevrilir). `_` ve `%` joker
değildir, olduğu gibi aranır. Tam eşleşme en üstte döner. Her sonuçta `relation` alanı vardır:

| `relation` | Anlamı |
|---|---|
| `none` | Aranızda kayıt yok |
| `friend` | Arkadaşsınız |
| `sent` | Sen istek gönderdin, bekliyor |
| `received` | O istek gönderdi, bekliyor |
| `blocked` | Sen engelledin |

Engellediğin ve seni engelleyen kullanıcılar sonuçlarda çıkmaz; tek istisna,
kendi engellediklerini görebilmen için `blocked` durumudur.

## 5. Hata kodları

| Kod | HTTP | Ne zaman |
|---|---|---|
| `unauthorized` | 401 | Üye oturumu yok ya da süresi dolmuş |
| `user_not_found` | 404 | Bu kullanıcı adıyla aktif bir okur yok |
| `friend_request_not_found` | 404 | İstek yok, sana ait değil ya da durumu uygun değil |
| `friendship_not_found` | 404 | Arkadaşlık yok ya da sen tarafı değilsin |
| `block_not_found` | 404 | Böyle bir engel yok |
| `self_friendship` | 422 | Kendine istek gönderdin |
| `already_friends` | 409 | Zaten arkadaşsınız |
| `request_already_sent` | 409 | Bu okura zaten bir istek gönderdin |
| `request_blocked` | 409 | Taraflardan biri diğerini engellemiş (istek gönderirken) ya da seni engelleyen bir okuru engellemeye çalıştın |
| `already_blocked` | 409 | Bu okuru zaten engelledin |
| `friend_limit_reached` | 409 | 200 arkadaş sınırına ulaşıldı |
| `pending_limit_reached` | 429 | 30 bekleyen giden istek sınırına ulaşıldı |
| `too_many_attempts` | 429 | Saatte 20 istek sınırı aşıldı; `Retry-After` başlığı bekleme süresini (saniye) verir |

Başkasının kaydıyla işlem yapılmaya çalışılırsa `403` değil `404` döner: kaydın
var olup olmadığı sızdırılmaz. Aynı gerekçeyle `request_blocked` mesajı, engeli
kimin koyduğunu söylemez.

## 6. Yapay zeka kullanımı

Bu modül Claude (Opus 5.5) ile eşli programlama yöntemiyle yazıldı. Takım üyesi
kuralları ve sözleşmeyi belirledi, yapay zeka taslak kodu ve testleri üretti,
üretilen her parça gözden geçirilip düzeltildikten sonra işlendi. Ayrıntılı
döküm `docs/14_friends_ai_log.md` dosyasındadır.
