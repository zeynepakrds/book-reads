# BookReads — `users` Tablosu ve Kimlik Doğrulama Önerisi

**Sorumlu:** Kitap API'si ve Veri Entegrasyonu (Beyza Taşpınar), K3: veritabanı ve `users` tablosu
**Muhatap:** Web ekibi (beratssen, alimertx), Gamification ekibi (Burak, Derya), tüm ekip
**Durum:** **D1 = B ve D2 = `users.role` önerildiği gibi uygulandı** (`docs/10`). Ekip itiraz ederse oturum katmanı değişir. D3–D5 hâlâ açık.
**İlgili belgeler:** `docs/04` (gamification tabloları `users(id)`'ye bağlanıyor), `docs/06` Açık Konu 1 (yönetici yetkisi), `docs/08` Bölüm 6.2

---

## 1. Neden bu belge?

Üç iş aynı karara bağlı:

1. `docs/04`'teki gamification tabloları (`user_gamification`, `reading_logs`, `user_completed_books` …) `REFERENCES users(id)` diyor, ama `users` tablosu henüz yok.
2. Kitap API'sinin yönetici uçları geçici bir servis anahtarıyla (`BOOKS_ADMIN_TOKEN`) korunuyor.
3. Web uygulaması üyeleri ve oturumları JSON dosyasında tutuyor. PostgreSQL'e geçişte bunların taşınması gerekiyor.

Önce **kimin kimlik doğrulayacağına** karar vermemiz gerekiyor; tablo tasarımı ondan sonra kesinleşir.

---

## 2. Bugünkü durum (web)

| Konu | Şu anki uygulama (`web/lib/server/`) |
|---|---|
| Üye kaydı | `users.ts`: kullanıcı adı (3–20, `^[a-z0-9](?:[a-z0-9_.]{1,18}[a-z0-9])$`), e-posta (küçük harf), şifre |
| Şifre | `password.ts`: scrypt (N=32768, r=8, p=1, 32 bayt), biçim `scrypt:N:r:p:tuz:özet`, NFKC |
| Üye oturumu | 256 bit rastgele anahtar çerezde; sunucuda yalnızca SHA-256 özeti (hex). 12 saat ya da "beni hatırla" ile 30 gün. Kullanıcı başına en fazla 10 oturum |
| Yönetici | Tek hesap; kullanıcı adı ve şifre özeti ortam değişkeninde (`ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH`). Ayrı çerez, 8 saat / 45 dk hareketsizlik, "diğer oturumları kapat" özelliği |
| Kimlik | `u-` + 12 hex (ör. `u-3f2a…`), UUID değil |
| Oyun verisi | `xp`, `weeklyXp`, `weekKey`, `streak`, `lastPlayedDay`, `badges`, `categoriesPlayed`, `quizzesCompleted` üye kaydının içinde |

Web'in güvenlik modeli iyi kurulmuş: özetlenmiş oturum anahtarı, HttpOnly çerez, sabit süreli karşılaştırma. Öneri bu modeli **korumak** üzerine kurulu.

> **Güncelleme (Aralık 2026):** Bu tablo, öneri yazıldığı zamanki web'i anlatır. Seçenek B uygulandı: `password.ts` ve web'in JSON deposu kaldırıldı. Şifreler aynı biçimle (`scrypt:N:r:p:tuz:özet`, N=32768, r=8, p=1) artık backend'de `app/core/auth/passwords.py` içinde özetlenip doğrulanır; üyeler ve oturumlar `users` / `user_sessions` tablolarındadır. Eski üyeler `python -m app.scripts.import_web_data` ile şifreleri değişmeden taşındı (bkz. `docs/10` Bölüm 5).

---

## 3. Karar 1: Kim kimlik doğrular?

### Seçenek A: Next.js oturumların sahibi, FastAPI'ye güvenir

Next.js giriş ve oturumu bugünkü gibi yönetir. FastAPI'yi yalnızca Next.js sunucusu çağırır; isteğe servis anahtarı ve kullanıcı kimliği başlığı (`X-User-Id`) ekler.

* ➕ Web'de en az değişiklik.
* ➖ FastAPI, kullanıcının gerçekten giriş yaptığını kendisi doğrulayamaz; servis anahtarı sızarsa herkesin adına işlem yapılabilir.
* ➖ Kullanıcılar ve oturumlar yine Next.js'te kalır; `users` tablosunu iki uygulama birlikte yazar.

### Seçenek B: FastAPI oturumların sahibi, oturumlar PostgreSQL'de (önerilen)

Giriş, kayıt ve oturum FastAPI'de. Oturum anahtarı bugünkü gibi rastgele 256 bittir; veritabanında yalnızca SHA-256 özeti tutulur. Next.js giriş formunu sunucu tarafında FastAPI'ye iletir, dönen anahtarı **HttpOnly çerezde** saklar ve sonraki isteklerde `Authorization: Bearer` olarak gönderir.

* ➕ Tek doğruluk kaynağı: kullanıcı, rol ve oturum aynı veritabanında.
* ➕ Web'in bugünkü güvenlik modeliyle aynı. Oturum kapatma ve "diğer oturumları kapat" doğrudan çalışır.
* ➕ Gamification uçları (`docs/04`) kullanıcıyı kendisi doğrular; istemcinin gönderdiği `user_id`'ye güvenmek gerekmez.
* ➖ Web'deki giriş/kayıt eylemlerinin FastAPI'yi çağıracak şekilde değişmesi gerekir (web ekibinin işi).

### Seçenek C: JWT (durumsuz belirteç)

* ➕ Her istekte veritabanına bakmadan doğrulama.
* ➖ Belirteç süresi dolmadan geri alınamaz: çıkış, "diğer oturumları kapat" ve hesabı askıya alma için ek bir kara liste gerekir; bu da durumsuzluk avantajını ortadan kaldırır.
* ➖ İmza anahtarı yönetimi ve yenileme belirteci (refresh token) ek karmaşıklık getirir.

**Öneri: Seçenek B.** Bu ölçekteki bir uygulamada her istekte bir birincil anahtar sorgusu sorun değil. Web'in bugünkü güvenli modeli korunur ve oturum iptali bugünkü gibi çalışır.

---

## 4. Karar 2: Yönetici nasıl tanımlanır?

Önerim, ayrı bir yönetici sistemi yerine `users.role` sütunu kullanmak (`member` veya `admin`):

* İlk yönetici bir komutla atanır (`python -m app.scripts.make_admin <kullanıcı_adı>`), bugünkü `scripts/admin-kur.mjs`'nin yerine geçer.
* Yönetici oturumları daha kısa sürer: bugünkü gibi 8 saat ve 45 dakika hareketsizlik. Bu, `user_sessions.kind = 'admin'` ile ayrılır. Yönetici paneline girişte ayrı bir oturum açılır, üye oturumu panele yetki vermez.
* Kitap API'sindeki `require_admin` (`app/api/deps.py`) yalnızca bu oturumu kontrol edecek şekilde değişir. `BOOKS_ADMIN_TOKEN` komut satırı betikleri ve CI için kalabilir ya da kaldırılabilir.

Alternatif: bugünkü gibi ortam değişkeninde tek yönetici. Basit, ama yönetici başka kullanıcıların tablolarıyla ilişkilendirilemez ve denetim kaydı kişiye bağlanamaz.

> **Güncelleme (Aralık 2026):** Öneri `users.role` ile uygulandı, ama komut farklı oldu: `make_admin` betiği yazılmadı; rol `python -m app.scripts.users set-role <kullanıcı_adı> admin` ile verilir (`member` yapılınca yönetici oturumları kapanır). Web'deki `scripts/admin-kur.mjs` ve `ADMIN_USERNAME` / `ADMIN_PASSWORD_HASH` kaldırıldı. Yönetici paneli ayrı bir yönetici oturumuyla açılır (`POST /api/v1/admin/login`, `user_sessions.kind = 'admin'`, 8 saat / 45 dk hareketsizlik).
>
> `require_admin` (`app/api/deps.py`) iki yolu da kabul eder: yönetici oturumu ya da `BOOKS_ADMIN_TOKEN` servis anahtarı. Servis anahtarı betikler ve CI için kaldı; boş bırakılırsa yalnızca yönetici oturumu çalışır. Web servis anahtarını kullanmaz, yöneticinin kendi oturumunu iletir. Böylece `docs/06` Açık Konu 1 (yönetici yetkisi) uygulanmış durumdadır.

---

## 5. Önerilen tablolar (Seçenek B için)

```sql
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),

    username VARCHAR(20) NOT NULL UNIQUE
        CHECK (username ~ '^[a-z0-9]([a-z0-9_.]{1,18}[a-z0-9])$'),
    email VARCHAR(254) NOT NULL UNIQUE CHECK (email = lower(email)),
    -- Web ile aynı biçim: scrypt:N:r:p:tuz:özet. Mevcut özetler olduğu gibi taşınır.
    password_hash TEXT NOT NULL CHECK (password_hash LIKE 'scrypt:%'),

    display_name VARCHAR(24) NOT NULL CHECK (length(trim(display_name)) >= 2),
    avatar_color CHAR(7) NOT NULL CHECK (avatar_color ~ '^#[0-9a-f]{6}$'),
    avatar_icon VARCHAR(20) NOT NULL DEFAULT 'harf'
        CHECK (avatar_icon IN ('harf', 'kedi', 'kopek', 'tavsan', 'sincap', 'kus', 'balik', 'kaplumbaga', 'panda')),

    role VARCHAR(10) NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,     -- askıya alma (silmek yerine)

    -- Geçiş süresince: web'deki eski kimlik (u-xxxxxxxxxxxx). Taşıma bitince kaldırılır.
    legacy_id VARCHAR(40) NULL UNIQUE,

    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at TIMESTAMP WITH TIME ZONE NULL
);

CREATE TABLE user_sessions (
    token_hash CHAR(64) PRIMARY KEY,             -- SHA-256(anahtar), hex; anahtarın kendisi saklanmaz
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind VARCHAR(10) NOT NULL CHECK (kind IN ('member', 'admin')),
    created_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_seen_at TIMESTAMP WITH TIME ZONE NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    user_agent VARCHAR(300) NULL,
    ip INET NULL
);

CREATE INDEX idx_user_sessions_user ON user_sessions(user_id);
CREATE INDEX idx_user_sessions_expires ON user_sessions(expires_at);
```

**Bilerek `users` tablosuna konmayanlar:**

| Web alanı | Önerilen yer | Karar |
|---|---|---|
| `xp`, `streak`, `lastPlayedDay` | `user_gamification` (`total_xp`, `current_streak` …) | `docs/04`'te zaten tanımlı |
| `weeklyXp`, `weekKey` | `user_daily_progress` toplamından hesaplanabilir ya da `user_gamification`'a sütun | **Gamification ekibi** |
| `badges`, `categoriesPlayed`, `quizzesCompleted` | Ayrı tablolar (`user_badges` vb.) | **Gamification ekibi** |
| Arkadaşlıklar, quiz denemeleri, yorumlar, etkinlik | Kendi tabloları, `user_id UUID REFERENCES users(id)` | Sahibi olan ekip |

Böylece `users` yalnızca kimlik ve profil bilgisini tutar; oyun kurallarının verisi gamification ekibinde kalır.

---

## 6. Önerilen uçlar (taslak; karar sonrası `docs/06` biçiminde ayrıntılanır)

| Yöntem | Yol | Açıklama |
|---|---|---|
| POST | `/api/v1/auth/register` | Kayıt; kullanıcı adı/e-posta çakışmasında 409 |
| POST | `/api/v1/auth/login` | Kullanıcı adı veya e-posta + şifre; `{token, expires_at}` döner. Kullanıcı yoksa da şifre özeti hesaplanır (süre farkı bilgi sızdırmaz) |
| POST | `/api/v1/auth/logout` | Geçerli oturumu siler |
| GET | `/api/v1/auth/me` | Oturumdaki kullanıcı (web'deki `ClientAccount` karşılığı) |
| GET / DELETE | `/api/v1/auth/sessions` | Açık oturumları listele, "diğerlerini kapat" |
| PATCH | `/api/v1/users/me` | Görünen ad, avatar rengi ve simgesi |
| POST | `/api/v1/admin/login` | Yönetici oturumu (`role = 'admin'` gerekli, kısa ömürlü) |

Giriş ve kayıt uçlarında IP başına hız sınırı olur (web'deki `rate-limit.ts` ile aynı amaç).

---

## 7. Taşıma planı (JSON → PostgreSQL)

1. Her üyeye yeni bir UUID verilir; eski kimlik `legacy_id`'de tutulur.
2. **Şifre özetleri olduğu gibi kopyalanır.** Python'un `hashlib.scrypt` işlevi aynı parametrelerle aynı sonucu üretir; NFKC normalleştirmesi de aynı yapılır. Üyelerin şifre değiştirmesi gerekmez. Bu denendi: Node'un `crypto.scrypt` ile ürettiği bir özet (Türkçe karakterli şifreyle) Python'da doğrulandı, yanlış şifre reddedildi. Taşıma betiğine kalıcı bir test olarak da eklenecek.
3. Açık oturumlar taşınmaz: geçiş anında herkes bir kez yeniden giriş yapar. Daha basit ve güvenli.
4. Oyun verisi (`xp`, `streak` …) gamification ekibinin belirlediği tablolara, aynı betikle aktarılır.
5. Arkadaşlık, quiz ve yorum kayıtlarındaki `userId` değerleri `legacy_id` üzerinden yeni UUID'lere çevrilir. Her şey taşındıktan sonra `legacy_id` sütunu kaldırılır.
6. Betik tekrar çalıştırılabilir olur (`seed_books` gibi) ve önce `--dry-run` raporu verir.

---

## 8. Karar soruları

| # | Soru | Önerim | Karar verecek |
|---|---|---|---|
| D1 | Kimlik doğrulamayı kim yapar? (A / B / C) | **B**: FastAPI + PostgreSQL oturumları | Tüm ekip, özellikle web |
| D2 | Yönetici: `users.role` mü, ortam değişkeninde tek hesap mı? | **`users.role`** | Tüm ekip |
| D3 | `weeklyXp`, rozetler, kategori geçmişi, quiz sayısı nerede tutulur? | Gamification tabloları | Gamification ekibi |
| D4 | Hesap silme: gerçek silme mi, `is_active = false` mi? KVKK gereği kişisel verinin silinmesi istenirse ne olur? | Askıya alma + talep üzerine kişisel alanların anonimleştirilmesi | Tüm ekip |
| D5 | Web'in FastAPI'ye geçişi hangi sırayla olur? | Önce kitaplar (hazır), sonra giriş/kayıt, en son oyun verisi | Web ekibi |

Karar verildikten sonra yapılacaklar: `users` / `user_sessions` göçü, kimlik uçları ve testleri, `require_admin`'in oturuma bağlanması ve taşıma betiği. Hepsi bu belgedeki gibi önce sözleşme, sonra kod sırasıyla ilerler.
