# Quiz, Yorum ve Oyunlaştırma Okuma API'si

Bu belge, web'in eskiden kendi JSON deposunda yürüttüğü quiz, yorum ve arkadaş
akışı özelliklerinin FastAPI tarafındaki sözleşmesidir. Ayrıca oyunlaştırma
motorunun okuma uçlarını (profil ve sıralama) ve yönetim panelinin uçlarını
tanımlar.

| Parça | Dosya |
|---|---|
| Quiz, yorum, soru/yorum yönetimi, arkadaş akışı uçları | `app/api/content.py` |
| Yönetim paneli uçları | `app/api/admin_panel.py` |
| Profil ve sıralama uçları | `app/api/gamification.py` |
| İş kuralları | `app/services/quiz.py`, `app/services/comments.py`, `app/services/activity.py`, `app/services/gamification/read_service.py` |
| Tablolar | `app/db/content.py`, `migrations/versions/0006_quiz_and_comments.py` |
| Başlangıç verisi | `app/scripts/seed_content.py`, `app/db/seed/quiz_questions.json`, `app/db/seed/comments.json` |
| Testler | `tests/test_quiz/`, `tests/test_gamification/test_read_endpoints.py` |

Hata gövdesi `docs/06` Bölüm 3.7 ile aynıdır:

```json
{ "error": { "code": "attempt_finished", "message": "Bu tur bitmiş ya da bulunamadı." } }
```

Alan doğrulama hatalarında `details` listesi de gelir:

```json
{
  "error": {
    "code": "validation_error",
    "message": "Yorumun biraz kısa kaldı.",
    "details": [{ "loc": ["body", "text"], "msg": "too_short", "type": "validation_error" }]
  }
}
```

## 1. Amaç

Web uygulaması (`web/`) artık veri saklamaz. Quiz turları, puan, XP, yorumlar ve
arkadaşların son hareketleri backend'den gelir:

1. **Hile koruması tek yerde.** Süre sunucu saatiyle ölçülür, doğru cevap
   tarayıcıya tur bitmeden gitmez, puanı ve XP'yi sunucu hesaplar.
2. **XP tek kaynaktan.** Web'in `puan / 4` formülü kaldırıldı. Quiz XP'si
   oyunlaştırma motorunun kuralıyla, okuma XP'siyle aynı satıra yazılır (`docs/04`).
3. **Veri tek veritabanında.** Sorular, turlar ve yorumlar `books` ve `users`
   tablolarına yabancı anahtarla bağlıdır.

## 2. Veri modeli (Alembic `0006_quiz_and_comments`)

Tablolar `app/db/content.py` ile birebir aynıdır. Hepsi `alembic upgrade head` ile kurulur.

### `quiz_questions`

| Sütun | Tip | Açıklama |
|---|---|---|
| `id` | uuid | Birincil anahtar |
| `book_id` | uuid | `books(id)`, `ON DELETE CASCADE` |
| `position` | int | Kitap içindeki sıra (yeni soru sona eklenir) |
| `text` | varchar(300) | Soru metni (5–300 karakter) |
| `options` | jsonb | Tam 4 şık, her biri 1–120 karakter, birbirinden farklı |
| `correct_index` | smallint | 0–3 (`chk_quiz_questions_correct`) |
| `explanation` | varchar(400) | Açıklama (5–400 karakter) |
| `seed_key` | varchar(80) \| null | Başlangıç/aktarma kimliği (`1984-1` gibi), tekil |
| `created_at`, `updated_at` | timestamptz | |

İndeks: `idx_quiz_questions_book (book_id, position)`.

### `quiz_attempts`

| Sütun | Tip | Açıklama |
|---|---|---|
| `id` | uuid | Turun kimliği (`attempt_id`) |
| `user_id` | uuid | `users(id)`, `ON DELETE CASCADE` |
| `book_id` | uuid | `books(id)`, `ON DELETE CASCADE` |
| `mode` | varchar(10) | `tek` ya da `duello` (`chk_quiz_attempts_mode`) |
| `question_ids` | jsonb | Tur başında sabitlenen soru kimlikleri, sırasıyla |
| `current_index` | int | Sıradaki sorunun indeksi |
| `asked_at` | timestamptz \| null | Sıradaki sorunun süresinin sunucuda başladığı an; cevaptan sonra `NULL` |
| `score` | int | Turun puanı (yalnızca gösterim) |
| `correct_count` | int | Doğru sayısı |
| `fast_correct` | bool | 5 saniyenin altında en az bir doğru cevap var mı |
| `created_at` | timestamptz | |
| `finished_at` | timestamptz \| null | Son soru cevaplanınca dolar |

İndeks: `idx_quiz_attempts_user (user_id, finished_at)`. Bitmemiş turlar 2 saat
sonra, sonraki tur başlatılırken silinir. Bitmiş turlar arkadaş akışı için saklanır.

### `comments`

| Sütun | Tip | Açıklama |
|---|---|---|
| `id` | uuid | Birincil anahtar |
| `book_id` | uuid | `books(id)`, `ON DELETE CASCADE` |
| `user_id` | uuid \| null | Üye yorumunda dolu; editör (yönetici) yorumunda `NULL`. `ON DELETE CASCADE` |
| `author_name` | varchar(40) | Editör yorumunda gösterilen ad; üye yorumunda yazıldığı andaki ad |
| `author_color` | varchar(7) | `#rrggbb` |
| `author_icon` | varchar(20) \| null | Avatar simgesi |
| `body` | text | Yorum metni (2–500 karakter) |
| `likes` | int | Beğeni sayısı (`>= 0`) |
| `seed_key` | varchar(40) \| null | Başlangıç/aktarma kimliği (`c3` gibi), tekil |
| `created_at`, `updated_at` | timestamptz | |

İndeksler: `idx_comments_book (book_id, created_at)`, `idx_comments_user (user_id)`.

### Quiz XP'si nereye yazılır?

Bu tablolarda XP yoktur. Tur bitince XP, oyunlaştırma motorunun
`user_completed_quizzes` (`0004_gamification`, `UNIQUE (user_id, quiz_id)`) ve
`user_gamification` satırlarına yazılır. `quiz_id` olarak **kitabın kimliği**
verilir (takım kararı K2). Göç dosyası `0006`'nın açıklamasında hâlâ
"`quiz_id` = `quiz_attempts.id`" yazıyor. Bu, K2'den önceki tasarımdır; geçerli
kural `app/api/content.py::_finish` içindedir.

### Başlangıç verisi

```bash
python -m app.scripts.seed_books              # önce kitaplar (sorular kitaplara bağlı)
python -m app.scripts.seed_content --dry-run  # ne yapılacağını göster
python -m app.scripts.seed_content            # DATABASE_URL'deki veritabanına yaz
```

* Kaynak: `app/db/seed/quiz_questions.json` (8 kitap × 4 = 32 soru) ve
  `app/db/seed/comments.json` (16 örnek yorum). Başlangıç verisinin tek kaynağı
  bu dosyalardır.
* Kimlik `seed_key`'e yazılır; kayıt zaten varsa dokunulmaz. Betik tekrar
  çalıştırılabilir ve yöneticinin sonradan yaptığı düzenlemeleri ezmez.
* Kitabı katalogda olmayan kayıtlar atlanıp raporlanır.
* Örnek yorumların tarihi "şu kadar saat önce" (`hours_ago`) olarak, betiğin
  çalıştığı ana göre hesaplanır.
* `--database-url` verilmezse `DATABASE_URL` kullanılır.

Eski web JSON dosyasındaki sorular ve yorumlar için `python -m app.scripts.import_web_data`
kullanılır (bkz. `docs/10` Bölüm 5).

## 3. Kurallar

### 3.1 Quiz

| Kural | Değer |
|---|---|
| Soru başına süre | 20 saniye (`QUIZ_SECONDS`) |
| Ağ gecikmesi payı | 1,5 saniye (`GRACE`) |
| Doğru cevap puanı | `100 + 2 × kalan_saniye` |
| Kalan saniye | `max(0, 20 − tam_saniye(geçen − 1,5 sn))` |
| Yanlış ya da süre aşımı | 0 puan |
| "Hızlı doğru" | 5 sn + pay içinde doğru (`fast_correct`) |
| XP | doğru sayısı × `quiz_xp_per_correct` (`config/gamification.yaml`, şu an 5) |
| Tur başlatma sınırı | üye başına 10 dakikada 40 |
| Cevap sınırı | üye başına dakikada 120 |

- **Sunucu saati:** Sürenin başladığı an sunucuda tutulur (`asked_at`). İlk
  sorunun süresi tur başlarken, sonrakilerin süresi `next` isteğiyle başlar.
  Süre zaten işliyorsa `next` onu yeniden başlatmaz. Tarayıcıdaki sayaç yalnızca
  gösterimdir. Örnek: süre başladıktan 3 sn sonra gelen doğru cevapta sayılan
  süre 1,5 sn, kalan 19 sn, puan 138.
- **Tarayıcı yalnızca seçimini söyler:** Gövde `{"question_id", "choice"}`
  alanlarından oluşur. `choice = -1` "süre doldu" demektir. Gövdeye `points` ya da
  `score` eklense de yok sayılır.
- **Tek seferlik cevap, sıra atlanamaz:** Cevap, `current_index` ve `asked_at`
  üzerinde koşullu bir güncellemeyle yazılır. Aynı soruya gelen ikinci (ya da
  eşzamanlı) cevap `409 already_answered` alır. Sırası gelmemiş soru
  `409 out_of_order`, bitmiş tur `409 attempt_finished` döner.
- **Doğru cevap ve açıklama** soru listesinde ve tur başında **gönderilmez**;
  yalnızca o soru cevaplandıktan sonra cevap yanıtında gelir.
- **Tur sahibi:** Başka üyenin turuna yapılan istek `404 attempt_not_found` alır.
- **Modlar:** `tek` ve `duello`. İkisi de aynı soruları aynı kurallarla oynar;
  fark yalnızca web'in arayüzündedir (düello rakibi şimdilik web'de simüle
  ediliyor, `web/components/DuelArena.tsx`).
- **XP kitap başına bir kez (K2):** Bir üye bir kitabın quiz'inden yalnızca
  **ilk bitirdiği** turda XP alır; tek ve düello modu bu hakkı paylaşır. Sonraki
  turlar normal oynanır ve puanı gösterilir, ama `xp_gained = 0` ve
  `xp_already_awarded = true` döner. Kayıt `GamificationService.record_quiz`
  ile tek atomik işlemde yapılır.
- **Seri:** Quiz seriyi etkilemez; seri yalnızca okumayla
  (`POST /api/v1/reading-logs`) ilerler. Quiz XP'si seri çarpanına ve günlük
  okuma XP tavanına girmez, haftalık XP'ye sayılır.
- **Rozetler:** Tur sonundaki `new_badges`, turdan önceki ve sonraki profil
  karşılaştırılarak bulunur.

### 3.2 Yorumlar

| Kural | Değer |
|---|---|
| Uzunluk | 2–500 karakter (temizlendikten sonra) |
| Üye başına | 10 dakikada 5 yorum |
| Herkes için toplam | 10 dakikada 120 yorum |

- Metin temizlenir: kontrol karakterleri atılır, satır sonları sadeleşir.
- Yazarın adı, rengi ve simgesi istekten **değil**, oturumdaki üyeden alınır.
  Üye profilini değiştirirse yorumlarında da güncel hâli görünür.
- Yanıtta üyenin iç kimliği ya da e-postası yoktur. `mine` yalnızca oturumdaki
  üyenin kendi yorumunda `true` olur.
- Liste yeniden eskiye sıralanır.
- Yönetici üyesiz "editör" yorumu ekleyebilir. Bu yorumlarda ad (2–40 karakter),
  renk (`#rrggbb`) ve simge yorumun kendisinde durur. Üye yorumlarında yalnızca
  metin düzenlenebilir.

### 3.3 Sıralama ve profil

- **Haftalık XP:** Haftanın pazartesisinden bu yana okuma ve quiz'den kazanılan
  XP. Profilde üyenin kendi saat dilimi, sıralamada herkes için
  `Europe/Istanbul` kullanılır.
- **Güncel seri:** Saklanan seri, son işlenen günden bugüne kadar freeze
  kurallarıyla işlenerek gösterilir. Profil ve sıralama aynı değeri kullanır.
- **Sıralama (takım kararı K4)** deterministiktir:
  - `weekly`: haftalık XP ↓ → güncel seri ↓ → toplam XP ↓ → `user_id` ↑
  - `all`: toplam XP ↓ → güncel seri ↓ → `user_id` ↑

  `user_id` tekil olduğu için sıra tamdır; sayfalar arasında bir üye iki kez görünmez.
- Pasif üyeler listelenmez. Üye oturumuyla çağrılırsa, görenle arasında engel
  olan okurlar (iki yönde de) listeden çıkar (`docs/13`) ve görenin satırı
  `is_me: true` olur.
- **Arkadaş sıralaması (`scope=friends`):** Üye oturumu zorunludur
  (yoksa `401 unauthorized`). Listede yalnızca görenin kendisi ve kabul edilmiş
  arkadaşları vardır; bekleyen istekler ve engellenenler girmez. Sıralama (K4),
  dönem ve sayfalama kuralları aynıdır; `rank` ve `total` bu listeye göredir.
  Varsayılan `scope=all`.

### 3.4 Yetki

| Yetki | Nasıl |
|---|---|
| Herkese açık | Oturum gerekmez |
| Üye | Üye oturumu: `Authorization: Bearer <anahtar>` (`POST /api/v1/auth/login`). Yönetici oturumu üye yetkisi vermez |
| Yönetici | Yönetici oturumu (`POST /api/v1/admin/login`, yalnızca `users.role = 'admin'` olan üyeler) ya da `BOOKS_ADMIN_TOKEN` servis anahtarı |
| Yönetici oturumu | Yalnızca yönetici oturumu; servis anahtarı kabul edilmez |

Yönetici rolü `python -m app.scripts.users set-role <kullanıcı_adı> admin` ile verilir (`docs/10`).

## 4. Uçlar

### 4.1 Oyunlaştırma

| Yöntem | Yol | Yetki | İş |
|---|---|---|---|
| `GET` | `/api/v1/gamification/me` | Üye | XP, seviye, seri, freeze, haftalık XP, rozetler |
| `GET` | `/api/v1/leaderboard?period=weekly\|all&scope=all\|friends&page=1&size=20` | Herkese açık (`scope=friends`: üye) | Sayfalı sıralama (`size` 1–50, `page` ≥ 1) |

### 4.2 Quiz

| Yöntem | Yol | Yetki | İş |
|---|---|---|---|
| `GET` | `/api/v1/quiz/questions?book=` | Herkese açık | Sorular, doğru cevap olmadan (`book` verilmezse hepsi) |
| `GET` | `/api/v1/quiz/questions/counts` | Herkese açık | Kitap slug'ı → soru sayısı |
| `POST` | `/api/v1/quiz/attempts` | Üye | Tur başlat (`{"book_slug", "mode": "tek"\|"duello"}`), `201` |
| `POST` | `/api/v1/quiz/attempts/{attempt_id}/next` | Üye | Sonraki sorunun süresini başlat |
| `POST` | `/api/v1/quiz/attempts/{attempt_id}/answers` | Üye | Sıradaki soruyu cevapla (`{"question_id", "choice": -1..3}`) |

### 4.3 Yorumlar

| Yöntem | Yol | Yetki | İş |
|---|---|---|---|
| `GET` | `/api/v1/comments?book=` | Herkese açık (`book` zorunlu) | Kitabın yorumları, yeniden eskiye |
| `POST` | `/api/v1/comments` | Üye | Yorum yaz (`{"book_slug", "text"}`), `201` |

### 4.4 Arkadaş akışı

| Yöntem | Yol | Yetki | İş |
|---|---|---|---|
| `GET` | `/api/v1/friends/activity` | Üye | Arkadaşların XP/seri/rozet sayısı ve son quiz hareketleri |

Diğer arkadaşlık uçları için bkz. `docs/13`.

### 4.5 Yönetim: sorular ve yorumlar

| Yöntem | Yol | Yetki | İş |
|---|---|---|---|
| `GET` | `/api/v1/admin/questions?book=` | Yönetici | Sorular, doğru cevap, açıklama ve sırayla |
| `POST` | `/api/v1/admin/questions` | Yönetici | Soru ekle (`{"book_slug", "text", "options", "correct_index", "explanation"}`), `201` |
| `PATCH` | `/api/v1/admin/questions/{question_id}` | Yönetici | Soruyu düzenle (alanlar isteğe bağlı; `book_slug` ile başka kitaba taşınabilir) |
| `DELETE` | `/api/v1/admin/questions/{question_id}` | Yönetici | Soruyu sil, `204` |
| `GET` | `/api/v1/admin/comments?book=&page=1&size=50` | Yönetici | Yorumlar, sayfalı (`size` 1–100) |
| `POST` | `/api/v1/admin/comments` | Yönetici | Editör yorumu ekle (`{"book_slug", "author", "color", "icon", "text"}`), `201` |
| `PATCH` | `/api/v1/admin/comments/{comment_id}` | Yönetici | Metni ve (yalnızca editör yorumunda) yazar bilgisini düzenle |
| `DELETE` | `/api/v1/admin/comments/{comment_id}` | Yönetici | Yorumu sil, `204` |

### 4.6 Yönetim paneli

| Yöntem | Yol | Yetki | İş |
|---|---|---|---|
| `GET` | `/api/v1/admin/stats` | Yönetici | Genel bakış sayıları, sorusu 4'ten az olan kitaplar, kitap başına soru/yorum |
| `GET` | `/api/v1/admin/users?page=1&size=100` | Yönetici | Üyeler, en yeniler üstte (`size` 1–200). Şifre özeti asla dönmez |
| `DELETE` | `/api/v1/admin/users/{user_id}/sessions` | Yönetici | Üyenin tüm üye oturumlarını kapat |
| `DELETE` | `/api/v1/admin/users/{user_id}` | Yönetici | Üyeyi sil (`204`); bağlı satırlar `ON DELETE CASCADE` ile silinir |
| `GET` | `/api/v1/admin/sessions` | Yönetici oturumu | Kendi açık yönetici oturumların |
| `DELETE` | `/api/v1/admin/sessions` | Yönetici oturumu | Bu oturum dışındaki yönetici oturumlarını kapat |
| `DELETE` | `/api/v1/admin/books/{book_id}` | Yönetici | Kitabı sil (`204`); okuma ya da raf kaydı varsa `409 book_in_use` |

Kitap silinince soruları, yorumları ve quiz turları da silinir (`ON DELETE CASCADE`).
Okuma kayıtları ve raflar `ON DELETE RESTRICT` olduğu için bu kitaplar silinemez;
bu kayıtlar üyelerin XP geçmişidir.

## 5. Örnek istek ve yanıtlar

Örnekler testlerin donanımıyla (8 kitap, 32 soru, 16 yorum) üretilmiştir; alan
adları `tests/test_quiz/` ve `tests/test_gamification/test_read_endpoints.py`
ile aynıdır. Kimlikler kısaltılmıştır.

### 5.1 `GET /api/v1/quiz/questions?book=1984`

```json
{
  "items": [
    {
      "id": "3b2314e4-…",
      "book_slug": "1984",
      "text": "Romanın ana karakterinin adı nedir?",
      "options": ["O'Brien", "Winston Smith", "Big Brother", "Parsons"]
    }
  ]
}
```

Her öğede yalnızca `id`, `book_slug`, `text`, `options` vardır.

### 5.2 `GET /api/v1/quiz/questions/counts`

```json
{ "1984": 4, "donusum": 4, "hayvan-ciftligi": 4, "kucuk-prens": 4,
  "kurk-mantolu-madonna": 4, "sefiller": 4, "simyaci": 4, "suc-ve-ceza": 4 }
```

### 5.3 `POST /api/v1/quiz/attempts` → `201`

```json
{ "book_slug": "1984", "mode": "tek" }
```

```json
{
  "attempt_id": "e7123ee0-…",
  "mode": "tek",
  "seconds_per_question": 20,
  "questions": [
    { "id": "3b2314e4-…", "book_slug": "1984",
      "text": "Romanın ana karakterinin adı nedir?",
      "options": ["O'Brien", "Winston Smith", "Big Brother", "Parsons"] }
  ]
}
```

### 5.4 `POST /api/v1/quiz/attempts/{attempt_id}/answers`

```json
{ "question_id": "3b2314e4-…", "choice": 1 }
```

Tur sürerken:

```json
{
  "correct": true,
  "correct_index": 1,
  "explanation": "Winston Smith, Hakikat Bakanlığı'nda çalışan ve Parti'ye karşı gizlice düşünmeye başlayan kahramandır.",
  "points": 138,
  "score": 138,
  "done": false
}
```

Son soruda `done: true` ve tur özeti (`summary`) gelir. Örnek: 4 sorudan 3 doğru,
bu kitapta ilk bitirilen tur:

```json
{
  "correct": false,
  "correct_index": 2,
  "explanation": "Julia, Winston'ın Parti'ye karşı yasak ilişki yaşadığı kadındır.",
  "points": 0,
  "score": 414,
  "done": true,
  "summary": {
    "xp_gained": 15,
    "xp_already_awarded": false,
    "total_xp": 15,
    "level": 1,
    "leveled_up": false,
    "streak": 0,
    "correct_count": 3,
    "total": 4,
    "score": 414,
    "new_badges": []
  }
}
```

Aynı kitabın sonraki turlarında `summary.xp_gained = 0` ve
`summary.xp_already_awarded = true` olur; `total_xp` değişmez.

### 5.5 `POST /api/v1/quiz/attempts/{attempt_id}/next`

```json
{ "ok": true }
```

Tur bitmişse ya da soru kalmamışsa `{"ok": false}`.

### 5.6 `GET /api/v1/gamification/me`

Yeni üye, bir quiz turundan 15 XP almış (rozet listesi 8 öğedir, burada biri gösteriliyor):

```json
{
  "user_id": "a6ce228f-…",
  "total_xp": 15,
  "weekly_xp": 15,
  "level": { "current": 1, "current_level_xp": 0, "next_level_xp": 100,
             "xp_to_next_level": 85, "progress_pct": 15.0 },
  "streak": { "current": 0, "longest": 0, "today_counted": false,
              "freeze_credits": 1, "min_pages": 10 },
  "today": { "effective_date": "2026-12-20", "pages_read": 0, "daily_target_pages": 20 },
  "week_start": "2026-12-14",
  "timezone": "Europe/Istanbul",
  "stats": { "books_completed": 0, "total_pages_read": 0, "quizzes_completed": 1 },
  "badges": [
    { "code": "first_step", "title": "İlk Adım", "description": "İlk kitabını tamamla.",
      "category": "book", "earned": false, "current_value": 0, "target_value": 1,
      "progress_pct": 0.0 }
  ]
}
```

### 5.7 `GET /api/v1/leaderboard?period=weekly&size=2`

```json
{
  "period": "weekly",
  "week_start": "2026-12-14",
  "page": 1,
  "size": 2,
  "total": 2,
  "items": [
    { "rank": 1, "user_id": "a6ce228f-…", "username": "ayse", "display_name": "Ayşe Okur",
      "avatar_color": "#5b4cf0", "avatar_icon": "kedi", "total_xp": 15, "weekly_xp": 15,
      "level": 1, "current_streak": 0, "is_me": true },
    { "rank": 2, "user_id": "cc5a2f47-…", "username": "mert", "display_name": "Mert",
      "avatar_color": "#5b4cf0", "avatar_icon": "kedi", "total_xp": 0, "weekly_xp": 0,
      "level": 1, "current_streak": 0, "is_me": false }
  ]
}
```

### 5.8 `GET /api/v1/comments?book=1984` ve `POST /api/v1/comments`

```json
{
  "items": [
    {
      "id": "344d2496-…",
      "book_slug": "1984",
      "author": "Elif Kaya",
      "username": null,
      "color": "#f0476f",
      "icon": "kedi",
      "text": "Yenikonuş bölümü hâlâ aklımda. Kelimeler azalınca düşünmek de zorlaşıyor mu? Bence evet.",
      "likes": 12,
      "created_at": "2026-12-18T15:35:38.153651Z",
      "mine": false
    }
  ]
}
```

`username: null` editör (üyesiz) yorumudur. Üyenin yazdığı yorum (`201`):

```json
{ "book_slug": "1984", "text": "Harika bir kitap!" }
```

```json
{
  "id": "1e738f1c-…",
  "book_slug": "1984",
  "author": "Ayşe Okur",
  "username": "ayse",
  "color": "#5b4cf0",
  "icon": "kedi",
  "text": "Harika bir kitap!",
  "likes": 0,
  "created_at": "2026-12-20T17:35:38Z",
  "mine": true
}
```

### 5.9 `GET /api/v1/friends/activity`

```json
{
  "friends": [
    {
      "friendship_id": "c20f9c37-…",
      "username": "mert",
      "display_name": "Mert",
      "avatar_color": "#5b4cf0",
      "avatar_icon": "kedi",
      "total_xp": 15,
      "weekly_xp": 15,
      "streak": 0,
      "level": 1,
      "quizzes_completed": 1,
      "badge_count": 0,
      "last": { "book_slug": "1984", "book_title": "1984", "correct_count": 3,
                "total": 4, "xp_gained": 15, "at": "2026-12-16T09:00:12Z" }
    }
  ],
  "feed": [
    { "username": "mert", "display_name": "Mert", "avatar_color": "#5b4cf0",
      "avatar_icon": "kedi", "book_slug": "1984", "book_title": "1984",
      "correct_count": 3, "total": 4, "xp_gained": 15, "at": "2026-12-16T09:00:12Z" }
  ]
}
```

* Yalnızca kabul edilmiş ve aktif arkadaşlar görünür; e-posta ya da iç kimlik dönmez.
* Hareketler ayrı bir tabloda tutulmaz, bitmiş quiz turlarından türetilir.
  `feed` tüm arkadaşların en yeni 15 hareketidir (yeniden eskiye). `last`,
  arkadaşın en son hareketidir (yoksa `null`).
* `xp_gained`, o turun gerçekten kazandırdığı XP'dir: kitap başına ilk biten
  tur XP'yi alır, sonrakiler 0 gösterir.
* Arkadaşı olmayan üyeye `{"friends": [], "feed": []}` döner.

### 5.10 Yönetim

`GET /api/v1/admin/questions?book=1984`: herkese açık sorudaki alanlara ek
olarak `correct_index`, `explanation`, `position`:

```json
{
  "items": [
    {
      "id": "3b2314e4-…",
      "book_slug": "1984",
      "text": "Romanın ana karakterinin adı nedir?",
      "options": ["O'Brien", "Winston Smith", "Big Brother", "Parsons"],
      "correct_index": 1,
      "explanation": "Winston Smith, Hakikat Bakanlığı'nda çalışan ve Parti'ye karşı gizlice düşünmeye başlayan kahramandır.",
      "position": 1
    }
  ]
}
```

`GET /api/v1/admin/comments?size=1`:

```json
{ "page": 1, "size": 1, "total": 17, "items": [ { "id": "1e738f1c-…", "book_slug": "1984", "author": "Ayşe Okur", "username": "ayse", "color": "#5b4cf0", "icon": "kedi", "text": "Harika bir kitap!", "likes": 0, "created_at": "2026-12-20T17:35:38Z", "mine": false } ] }
```

`GET /api/v1/admin/stats`:

```json
{
  "books": 8,
  "questions": 32,
  "comments": 16,
  "comments_today": 0,
  "users": 2,
  "users_today": 2,
  "thin_books": [],
  "per_book": [ { "id": "8d8a33f1-…", "slug": "1984", "questions": 4, "comments": 2 } ]
}
```

`thin_books`: sorusu 4'ten az olan kitaplar (`{"slug", "title", "count"}`).

`GET /api/v1/admin/users?size=1`:

```json
{
  "page": 1,
  "size": 1,
  "total": 2,
  "items": [
    {
      "id": "a6ce228f-…",
      "username": "ayse",
      "email": "ayse@ornek.test",
      "display_name": "Ayşe Okur",
      "avatar_color": "#5b4cf0",
      "avatar_icon": "kedi",
      "role": "member",
      "is_active": true,
      "created_at": "2026-12-20T17:35:38+00:00",
      "last_login_at": "2026-12-20T17:35:38.258593+00:00",
      "open_sessions": 1,
      "comments": 1
    }
  ]
}
```

`DELETE /api/v1/admin/users/{user_id}/sessions` ve `DELETE /api/v1/admin/sessions`:

```json
{ "revoked": 1 }
```

`GET /api/v1/admin/sessions`:

```json
{
  "sessions": [
    { "id": "89ac2ccb3d16", "current": true,
      "created_at": "2026-12-20T17:35:38.424814+00:00",
      "last_seen_at": "2026-12-20T17:35:38.424814+00:00",
      "expires_at": "2026-12-21T01:35:38.424814+00:00",
      "user_agent": "testclient", "ip": null }
  ]
}
```

`id`, oturum anahtarı özetinin ilk 12 karakteridir; anahtarın kendisi dönmez.

## 6. Hata kodları

| Durum | `error.code` | Ne zaman |
|---|---|---|
| 401 | `unauthorized` | Üye uçlarında üye oturumu yok/geçersiz; yönetici uçlarında `Authorization` başlığı yok; `/admin/sessions`'ta yönetici oturumu yok |
| 403 | `forbidden` | Yönetici uçlarına geçersiz anahtar ya da yönetici olmayan bir oturumla gelindi |
| 404 | `book_not_found` | `book_slug` / `book` katalogda yok |
| 404 | `no_questions` | Kitabın sorusu yok (tur başlatılamaz) |
| 404 | `attempt_not_found` | Tur yok ya da başka üyenin |
| 404 | `question_not_found` | Soru yok |
| 404 | `comment_not_found` | Yorum yok |
| 404 | `user_not_found` | Üye yok |
| 409 | `attempt_finished` | Bitmiş tura cevap gönderildi |
| 409 | `already_answered` | Soru zaten cevaplandı (eşzamanlı ikinci cevap dahil) |
| 409 | `out_of_order` | Sırası gelmemiş soru cevaplandı |
| 409 | `member_comment` | Üye yorumunun yazar bilgisi değiştirilmek istendi |
| 409 | `cannot_delete_self` | Yönetici kendi hesabını silmek istedi |
| 409 | `cannot_delete_admin` | Yönetici hesabı silinmek istendi (önce rolü alınmalı) |
| 409 | `book_in_use` | Okuma ya da raf kaydı olan kitap silinmek istendi |
| 422 | `validation_error` | Alan eksik/hatalı: `mode`, `choice` aralık dışı, yorum 2–500 karakter dışı (`details[].msg`: `too_short` / `too_long`), soru alanları sınır dışı, şıklar aynı, `period`/`page`/`size` geçersiz |
| 429 | `too_many_attempts` | Tur başlatma, cevap ya da yorum sınırı aşıldı; `Retry-After` başlığı saniye cinsinden bekleme süresini verir |

Hız sınırı sayaçları sunucu belleğindedir: yeniden başlatınca sıfırlanır, birden
çok süreçte her süreç kendi sayar.
