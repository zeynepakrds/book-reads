# BookReads — Üyelik ve Oturum API'si

**Sorumlu:** Kitap API'si ve Veri Entegrasyonu (Beyza Taşpınar), K3
**Muhatap:** Web ekibi (beratssen, alimertx), Gamification ekibi (Burak, Derya)
**Durum:** Uygulandı. `docs/09`'daki önerilen kararlarla yazıldı: **D1 = B** (oturumlar FastAPI + PostgreSQL'de), **D2 = `users.role`**. Ekip itiraz ederse oturum katmanı değişir; `users` tablosu büyük ölçüde aynı kalır.
**İlgili belgeler:** `docs/09` (gerekçe ve seçenekler), `docs/04` (gamification tabloları `users(id)`'ye bağlanır), `docs/08` (kurulum)

---

## 1. Özet

* Kurallar web ile **aynıdır**: kullanıcı adı, e-posta, ayrılmış adlar, şifre kuralları (yaygın şifre listesi dahil), görünen ad, avatar renk ve simgeleri, oturum süreleri ve deneme sınırları. Farklar testlerle yakalanır (`tests/test_books/test_auth_core.py`, web dosyalarını okuyarak karşılaştırır).
* Şifre özeti biçimi web ile aynıdır (`scrypt:N:r:p:tuz:özet`). Web'in ürettiği özetler burada doğrulanır; üyeler taşınırken şifre değişmez.
* İstemciye 256 bitlik rastgele bir anahtar verilir; veritabanında yalnızca SHA-256 özeti tutulur.
* Üye ve yönetici oturumları **ayrıdır**: üye oturumu yönetim uçlarını, yönetici oturumu üye uçlarını açmaz (web'deki gibi).
* Oyun verisi (XP, seri, rozet, quiz sayısı) bu tablolarda **yoktur**; gamification tablolarına aittir (D3).

---

## 2. Tablolar (göç `0003`)

**`users`**: `id` (UUID), `username` (benzersiz, küçük harf), `email` (benzersiz, küçük harf), `password_hash`, `display_name`, `avatar_color`, `avatar_icon`, `role` (`member` | `admin`), `is_active`, `legacy_id` (web'deki eski kimlik, taşıma bitince kaldırılacak), `created_at`, `updated_at`, `last_login_at`.

**`user_sessions`**: `token_hash` (birincil anahtar, SHA-256 hex), `user_id` → `users(id)` `ON DELETE CASCADE`, `kind` (`member` | `admin`), `created_at`, `last_seen_at`, `expires_at`, `user_agent`, `ip` (PostgreSQL'de `INET`).

PostgreSQL'de ek kısıtlar: kullanıcı adı biçimi, `#rrggbb` renk, 64 haneli hex özet.

Gamification tabloları `users(id)`'ye artık `REFERENCES users(id)` ile bağlanabilir.

---

## 3. Uçlar

Anahtar `Authorization: Bearer <anahtar>` başlığıyla gönderilir.

| Yöntem | Yol | Yetki | Açıklama |
|---|---|---|---|
| POST | `/api/v1/auth/register` | — | Kayıt. Oturum da açılır (kalıcı, 30 gün). `201` |
| POST | `/api/v1/auth/login` | — | Kullanıcı adı ya da e-posta + şifre. `remember: true` → 30 gün, değilse 12 saat |
| POST | `/api/v1/auth/logout` | Üye | Bu oturumu kapatır. `204` |
| GET | `/api/v1/auth/me` | Üye | Oturumdaki üye |
| GET | `/api/v1/auth/sessions` | Üye | Açık oturumlar (anahtar değil, 12 karakterlik kısa kimlik döner) |
| DELETE | `/api/v1/auth/sessions` | Üye | Bu oturum dışındakileri kapatır: `{"revoked": n}` |
| PATCH | `/api/v1/users/me` | Üye | `display_name`, `avatar_color`, `avatar_icon` |
| POST | `/api/v1/users/me/password` | Üye | `current_password`, `new_password`; diğer tüm oturumlar kapanır. `204` |
| POST | `/api/v1/admin/login` | — | Yönetici girişi (`role = 'admin'` gerekli). 8 saat; 45 dk hareketsizlikte kapanır |
| POST | `/api/v1/admin/logout` | Yönetici | `204` |
| GET | `/api/v1/admin/me` | Yönetici | Oturumdaki yönetici |

**Kitap yönetimi uçları** (`POST /api/v1/books`, `/import`, `PATCH`) artık yönetici oturumunu kabul eder. `BOOKS_ADMIN_TOKEN` servis anahtarı sunucular arası işler (betikler, CI) için kalır.

### 3.1. Örnek: giriş

```http
POST /api/v1/auth/login
{"identifier": "beyza", "password": "…", "remember": true}
```

```json
{
  "user": {
    "id": "6f1c…", "username": "beyza", "email": "beyza@example.com",
    "display_name": "Beyza", "avatar_color": "#5b4cf0", "avatar_icon": "kedi",
    "role": "member", "created_at": "2026-12-11T19:30:00Z", "last_login_at": "2026-12-11T19:30:00Z"
  },
  "session": {
    "token": "x2c…(43 karakter)", "kind": "member",
    "expires_at": "2027-01-10T19:30:00Z", "persistent": true
  }
}
```

Anahtar **yalnızca bu yanıtta** döner, sunucuda saklanmaz.

### 3.2. Hatalar

Gövde kitap uçlarıyla aynıdır (`docs/06` Bölüm 3.7). Alan hataları `details` içinde, alan adı `loc`'un son öğesidir:

```json
{"error": {"code": "validation_error", "message": "Birkaç şeyi düzeltmemiz lazım.",
  "details": [{"loc": ["body", "username"], "msg": "Bu kullanıcı adı kullanılamaz.", "type": "validation_error"}]}}
```

| Kod | Durum | Ne zaman |
|---|---|---|
| `validation_error` | 422 | Kural ihlali (mesajlar web formundakilerle aynı Türkçe metin) |
| `username_taken` / `email_taken` | 409 | Kayıtta çakışma |
| `invalid_credentials` | 401 | Yanlış kullanıcı adı/şifre (hangisinin yanlış olduğu söylenmez). Şifre değiştirmede yanlış mevcut şifre: 403 |
| `unauthorized` | 401 | Oturum yok, geçersiz ya da süresi dolmuş |
| `forbidden` | 403 | Kitap yönetiminde yönetici yetkisi yok |
| `too_many_attempts` | 429 | Deneme sınırı; `Retry-After` başlığı saniye cinsinden |

### 3.3. Deneme sınırları (web ile aynı)

* **Giriş:** 15 dakikada IP başına 10, kullanıcı adı/e-posta başına 8, toplam 300 **başarısız** deneme. Başarılı giriş IP ve kimlik sayaçlarını sıfırlar. Yönetici girişi ayrı sayılır.
* **Kayıt:** 1 saatte IP başına 10 deneme.
* IP, kitap aramasındaki gibi bulunur: `X-Forwarded-For` yalnızca `TRUSTED_PROXIES`'ten gelirse dikkate alınır (`docs/08` Bölüm 3).
* Sayaçlar bellektedir; birden çok süreçte paylaşılan bir depo gerekir.

---

## 4. Web ekibi için: geçiş

Web, backend'e geçmeden önce üyeleri `data/ayrac-db.json` dosyasında tutuyordu. Geçiş (D5) bu adımlarla yapıldı; web artık kendi deposunu kullanmıyor, üyeler ve oturumlar yalnızca backend'de:

1. **Çerezler web'de kalır.** Next.js sunucu eylemi API'yi çağırır, dönen `session.token`'ı bugünkü çerez adıyla kurar (`ayrac-oturum`, HttpOnly, SameSite=Lax; `persistent` ise `maxAge` = `expires_at`'e kalan süre). Yönetici için `ayrac-yonetim`, SameSite=Strict, `maxAge` yok.
2. Sonraki isteklerde çerezdeki anahtar `Authorization: Bearer` olarak iletilir; kullanıcının IP'si `X-Forwarded-For` ile gönderilir.
3. `getCurrentUser()` → `GET /api/v1/auth/me`; `ClientAccount`'taki `displayName/color/icon` → `display_name/avatar_color/avatar_icon`. XP, seri ve rozetler gamification uçlarından gelecek.
4. Eski JSON dosyasındaki veri bir kez aktarılır (Bölüm 5). Açık oturumlar taşınmaz: herkes bir kez yeniden giriş yapar.
5. `ADMIN_USERNAME` / `ADMIN_PASSWORD_HASH` kaldırıldı; yöneticiler `role = admin` olan üyelerdir. Rol komutla verilir (Bölüm 5).

Web'in yerel şifre kuralları (`password-strength.ts`) canlı gösterge için kalabilir; asıl karar sunucuda verilir ve sonuç aynıdır.

---

## 5. Komutlar

```bash
# Göçler (users ve user_sessions dahil)
alembic upgrade head

# Eski web JSON verisini aktar: önce deneme, sonra gerçek. Tekrar çalıştırılabilir.
python -m app.scripts.import_web_data web/data/ayrac-db.json --dry-run
python -m app.scripts.import_web_data web/data/ayrac-db.json

# Yönetici rolü ver / al (alınınca yönetici oturumları kapanır)
python -m app.scripts.users set-role kullanici_adi admin
python -m app.scripts.users set-role kullanici_adi member
```

`import_web_data` eski dosyadaki (sürüm 3) **üyeleri, kitapları, soruları, yorumları ve arkadaşlıkları** aktarır:

* **Üyeler:** kullanıcı adı, e-posta, şifre özeti, görünen ad, avatar, kayıt ve son giriş zamanı; web kimliği `legacy_id`'ye yazılır. Şifre özeti biçimi iki tarafta aynı olduğu için şifreler değişmez.
* **Kitaplar:** katalogda olmayanlar `source = manual` olarak eklenir; var olanlara dokunulmaz.
* **Sorular ve yorumlar:** web kimliği `seed_key`'e yazılır; aynı anahtar varsa atlanır. Üye yorumları `legacy_id` üzerinden yeni üyeye bağlanır.
* **Arkadaşlıklar:** kabul edilmiş ve bekleyen istekler (iki üye de aktarıldıysa).

Kurala uymayan kayıtlar atlanıp raporlanır. XP, seri, rozet ve quiz geçmişi taşınmaz (oyun verisi oyunlaştırma motorunda sıfırdan başlar); yönetici oturumları ve denetim kayıtları da taşınmaz.

Eski `python -m app.scripts.users import-web <dosya> [--dry-run]` komutu hâlâ vardır, ama **yalnızca üyeleri** aktarır. `import_web_data` üyeleri aynı fonksiyonla aktardığı için ikisini art arda çalıştırmak çift kayıt üretmez.

Yönetici atamak için üyenin rolü değiştirilir: `python -m app.scripts.users set-role <kullanıcı_adı> admin`. Rol `member` yapılınca üyenin yönetici oturumları kapanır.

---

## 6. Açık konular

1. **D1/D2 itirazı:** Ekip farklı karar verirse oturum uçları değişir; `users` tablosu ve taşıma betiği büyük ölçüde aynı kalır.
2. **D4 Hesap silme:** Uç yok. Şimdilik `is_active = false` girişleri engeller; KVKK silme talebi için anonimleştirme kararı bekleniyor.
3. **E-posta doğrulama ve şifre sıfırlama:** Web'de de yok; e-posta gönderimi kararı gerekiyor.
4. **Gamification bağlantısı:** `user_xp_events` vb. tabloların `users(id)`'ye bağlanması gamification ekibinin göçünde yapılmalı.
