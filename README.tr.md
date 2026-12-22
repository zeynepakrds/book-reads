[🇹🇷 Türkçe](README.tr.md) | [🇬🇧 English](README.md)

# BookReads 📚

![Gamification CI](https://github.com/zeynepakrds/book-reads/actions/workflows/gamification-ci.yml/badge.svg)
![Books API CI](https://github.com/zeynepakrds/book-reads/actions/workflows/books-api-ci.yml/badge.svg)
[![Kalite Kapısı](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Güvenlik](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=security_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Güvenilirlik](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=reliability_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Bakım Kolaylığı](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=sqale_rating)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
[![Kapsam](https://sonarcloud.io/api/project_badges/measure?project=zeynepakrds_book-reads&metric=coverage)](https://sonarcloud.io/summary/new_code?id=zeynepakrds_book-reads)
![Friends CI](https://github.com/zeynepakrds/book-reads/actions/workflows/friends-ci.yml/badge.svg)

BookReads, Goodreads'ten ilham alan ve oyunlaştırma özellikleri içeren bir kitap okuma takip uygulaması projesidir.

Bu proje, AI-Based Development dersi kapsamında yedi kişilik bir öğrenci ekibi tarafından geliştirilmektedir.

## Projenin Amacı

Amacımız, kitap takibini XP (deneyim puanı), okuma serileri (streak), kişisel hedefler ve kitap quizleriyle birleştirerek düzenli okuma alışkanlığı kazanmayı teşvik eden bir uygulama geliştirmektir.

## Özellikler

- **Kitap kataloğu:** özet, ana fikirler ve yorumlar içeren kitap sayfaları; katalog araması ve Google Books araması
- **Google Books'tan aktarma:** yöneticiler Google Books'ta arayıp kitabı kataloğa ekler
- **Okuma rafları:** "Okuyacağım", "Okuyorum" ve "Okudum"
- **Günlük okuma kaydı:** bugün okunan sayfa sayısı kaydedilir; biten kitap "Okudum" rafına geçer
- **XP, seviye, seri (streak) ve freeze:** backend'in oyunlaştırma motoru hesaplar; seri yalnızca okumayla ilerler, haftalık freeze hakkı kaçırılan bir günü korur
- **Rozetler:** ilerlemesi görünen 8 başarı rozeti
- **Quiz ve düello:** süreli sorular, puan sunucuda hesaplanır; quiz XP'si her kitap için bir kez verilir; düellodaki rakip şimdilik bilgisayar
- Kitap sayfalarında **yorumlar**
- **Arkadaşlar:** istekler, arkadaş listesi, arkadaş hareketleri ve engelleme
- **Liderlik tablosu:** haftalık ve tüm zamanlar
- **Yönetim paneli:** kitaplar, sorular, yorumlar, üyeler ve açık yönetici oturumları

## Planlanan

Bunlar henüz yapılmadı:

- E-posta doğrulama ve şifre sıfırlama (bir e-posta servisi gerekiyor)
- Gerçek oyunculara karşı düello
- Günlük okuma hedefini değiştirme (şimdilik sabit 20 sayfa, [`config/gamification.yaml`](config/gamification.yaml) dosyasında)

## Teknolojiler

| Katman | Teknoloji |
|---|---|
| Backend | Python, FastAPI 0.115+, Uvicorn, Pydantic 2 |
| Veritabanı | SQLAlchemy 2.0, Alembic migration'ları; geliştirmede SQLite, PostgreSQL (psycopg 3) |
| Frontend | Next.js 15 (App Router), React 19, TypeScript 5, Tailwind CSS 4 |
| Harici API | Google Books API |
| Test | pytest 8, pytest-cov; Node.js ile yazılmış uçtan uca testler (`web/tests/`) |
| Kod Kalitesi | ruff, SonarQube Cloud ([rapor](https://sonarcloud.io/summary/overall?id=zeynepakrds_book-reads)) |
| Takım Çalışması | GitHub Issues, Pull Requests, GitHub Actions |

## Mimari

```
Tarayıcı  →  Next.js (web/)  →  FastAPI (app/)  →  SQLite / PostgreSQL
```

- **Backend (`app/`):** verinin tek kaynağı. REST API'yi (`/api/v1/...`) sunar; veritabanı, kimlik doğrulama ve oyunlaştırma kuralları ondadır.
- **Web (`web/`):** Next.js arayüzü. Veri saklamaz. Backend'e yalnızca sunucu tarafından, `BACKEND_URL` ile bağlanır; tarayıcı backend'le doğrudan konuşmaz. Oturum anahtarı httpOnly çerezde durur ve backend'e `Authorization: Bearer` olarak iletilir.

## Yapay Zekâ Araçları

Yapay zekâ; tasarım, kod, test ve belgelerde geliştirme yardımcısı olarak kullanıldı. Çıktıları otomatik testler, ruff, CI ve pull request incelemesiyle denetlendi.

| Araç | Kullanım alanı |
|---|---|
| Claude / Claude Code (Anthropic) | Arkadaşlık modülü ve arkadaş sıralaması: API sözleşmesi, kod, test ve belgeler ([docs/14](docs/14_friends_ai_log.md)). Kitap API'si, Google Books entegrasyonu ve üyelik: API sözleşmeleri, kod, test ve belgeler. Web uygulaması ([web/README](web/README.md)). Diğer bazı commit'lerde ortak yazar |
| ChatGPT (OpenAI) | Okuma rafları: API tasarımı, test senaryoları ve hata analizi ([yapay zekâ geliştirme kaydı](docs/AI_DEVELOPMENT_LOG.md)) |
| Antigravity (Gemini) | Bazı commit'lerde ortak yazar |

## Zorluklar ve Çözümler

| Zorluk | Çözüm |
|---|---|
| Aynı anda gelen iki istek, aynı iki kişi için iki arkadaşlık satırı oluşturabiliyordu | Her çift için tek satır; veritabanı kısıtlarıyla korunur (`uq_friendships_pair`, `chk_friendships_order`) |
| Kullanıcı aramasındaki `_` karakteri SQL'de joker karakter gibi davranıyordu | `startswith(..., autoescape=True)` |
| Çok uzun ya da bölünmüş okuma oturumlarıyla haksız XP kazanılabilirdi | Azalan verim, günlük XP tavanı ve oturumu bölmenin XP'yi değiştirmemesi |
| Okuma rafları: UUID tür uyuşmazlığı, eksik bir uç ve döngüsel import | Testler ve OpenAPI uç listesiyle bulunup düzeltildi |
| Arkadaş sıralaması testlerden ve CI'dan geçti, ama yalnızca 50 kişi gösteriyordu ve eşitlik sırasını bozabiliyordu | Pull request incelemesinde bulundu; web artık bütün sayfaları okuyor ve backend'in sırasını koruyor |

Son örnek en önemli dersimiz: testlerin geçmesi bir özelliğin eksiksiz olduğunu göstermez; yapay zekânın yazdığı kodun insan tarafından incelenmesi hâlâ önemlidir.

## Kurulum

### Gerekenler

- Python 3.10 veya üstü (CI 3.10, 3.12 ve 3.13'ü dener)
- Node.js 18.18 veya üstü (22 LTS önerilir)
- Git

### 1. Backend

Bu komutlar repo kökünde çalıştırılır.

```bash
python -m venv .venv
source .venv/bin/activate            # Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
alembic upgrade head                 # tabloları oluşturur
python -m app.scripts.seed_books     # 8 başlangıç kitabı
python -m app.scripts.seed_content   # başlangıç quiz soruları ve yorumlar
uvicorn app.main:app --reload
```

- API belgeleri: http://127.0.0.1:8000/docs
- Sağlık kontrolü: http://127.0.0.1:8000/health

**Ayarlar:** backend yalnızca ortam değişkenlerini okur; `.env` dosyasını kendisi **yüklemez**. Tüm değişkenler [`.env.example`](.env.example) dosyasında listelenir. Yerelde çalıştırmak için hiçbir değişken gerekmez: `DATABASE_URL` yoksa backend `./bookreads-dev.db` (SQLite) kullanır. Değişkeni, komutları çalıştıracağınız terminalde önceden verin:

```bash
# bash / macOS / Linux
export DATABASE_URL="sqlite:///./bookreads-dev.db"
# ya da .env.example'dan kopyalanan bir .env dosyasını yükleyin
cp .env.example .env
set -a; source .env; set +a
```

```powershell
# Windows PowerShell
$env:DATABASE_URL = "sqlite:///./bookreads-dev.db"
```

### 2. Web

İkinci bir terminalde:

```bash
cd web
npm install
cp .env.example .env.local           # Windows PowerShell: Copy-Item .env.example .env.local
npm run dev
```

`web/.env.local` içindeki `BACKEND_URL`'i backend'in adresine göre ayarlayın (varsayılan `http://127.0.0.1:8000`). Site http://localhost:3000 adresinde açılır. Ayrıntılar: [web/README.md](web/README.md).

### 3. Yönetici hesabı

Sitede normal bir üye olun, sonra repo kökünde o üyeye yönetici rolü verin:

```bash
python -m app.scripts.users set-role <kullanici-adi> admin
```

Yönetim paneli http://localhost:3000/yonetim adresindedir; aynı kullanıcı adı ve şifreyle girilir. `set-role <kullanici-adi> member` rolü geri alır.

### Eski web verisini taşıma (isteğe bağlı)

Web'in eski sürümünden kalan bir `web/data/ayrac-db.json` dosyanız varsa üyeleri, kitapları, soruları, yorumları ve arkadaşlıkları aktarabilirsiniz. Önce deneme modunu, sonra gerçek aktarımı çalıştırın:

```bash
python -m app.scripts.import_web_data web/data/ayrac-db.json --dry-run
python -m app.scripts.import_web_data web/data/ayrac-db.json
```

### PostgreSQL ile çalıştırma

`alembic upgrade head`, seed komutları ve `uvicorn`'dan önce `DATABASE_URL`'i verin (`.env.example`'daki biçimde; kendi parolanızı yazın):

```bash
export DATABASE_URL="postgresql+psycopg://bookreads:PAROLA@localhost:5432/bookreads"
```

### CORS ve vekil sunucular

- `CORS_ORIGINS`: API'yi tarayıcıdan doğrudan çağırabilecek kökenler. Web uygulaması backend'i kendi sunucusundan çağırdığı için yerelde gerekmez.
- `TRUSTED_PROXIES`: `X-Forwarded-For` başlığına güvenilen adresler; hız sınırları ziyaretçinin IP'sine göre çalışsın diye. Varsayılan (`127.0.0.1,::1`) aynı makinede çalışan web sunucusu için uygundur.

## Testler

### Backend

Repo kökünde çalıştırılır:

```bash
python -m pytest -q                         # tüm testler
python -m pytest tests/test_books           # kitaplar, üyeler ve oturumlar
python -m pytest tests/test_reading_shelves # okuma rafları
python -m pytest tests/test_friends         # arkadaşlık ve engelleme
python -m pytest tests/test_gamification    # oyunlaştırma motoru ve uçları
python -m pytest tests/test_quiz            # quiz, yorumlar, yönetim paneli, veri aktarımı
```

Testler geçici bir SQLite veritabanı kullanır. PostgreSQL'de çalıştırmak için `TEST_DATABASE_URL` verin.

ruff her modül için, her iş akışında tanımlı yollar ve kurallarla çalışır. Örneğin Books API denetimi:

```bash
ruff check app/core/books app/core/auth app/core/rate_limit.py app/api app/db app/services app/scripts app/main.py app/config.py migrations tests/test_books tests/test_reading_shelves --select E4,E7,E9,F,I,B,UP --target-version py310
```

Arkadaşlık ve oyunlaştırma denetimleri [friends-ci.yml](.github/workflows/friends-ci.yml) ve [gamification-ci.yml](.github/workflows/gamification-ci.yml) dosyalarındadır.

### Web

`web/` içinde çalıştırılır:

```bash
npm run typecheck
npm run build
npm run test:e2e
```

`npm run test:e2e` kendi geçici backend'ini (migration'lar, başlangıç verisi, `uvicorn`) ve ayrı bir web sunucusunu açar; bu yüzden Python ortamı hazır olmalıdır. Python'u önce `PYTHON` değişkeninde, sonra repo kökündeki `.venv`'de, sonra `PATH`'te arar. Bkz. [web/README.md](web/README.md#testler).

### CI

| İş akışı | Çalıştırdıkları |
|---|---|
| [Books API CI](.github/workflows/books-api-ci.yml) | ruff; Python 3.10, 3.12, 3.13 (SQLite) ve PostgreSQL 16 üzerinde `tests/test_books` ve `tests/test_reading_shelves` |
| [Friends CI](.github/workflows/friends-ci.yml) | ruff; Python 3.10, 3.12, 3.13 (SQLite) ve PostgreSQL 16 üzerinde `tests/test_friends` |
| [Gamification CI](.github/workflows/gamification-ci.yml) | ruff; Python 3.10, 3.12, 3.13 üzerinde kapsam ölçümlü `tests/test_gamification` |
| [SonarCloud](.github/workflows/sonarcloud.yml) | kapsam ölçümlü tüm testler (`tests/`), ardından SonarQube Cloud taraması |

Web denetimleri (`typecheck`, `build`, `test:e2e`) CI'da çalışmaz; yerelde çalıştırın.

## Takım Çalışma Düzeni

- `main` branch'i projenin kararlı sürümünü temsil eder.
- Görevler GitHub Issues üzerinden takip edilir.
- Özellikler ayrı branch'lerde geliştirilir.
- Değişiklikler Pull Request (PR) üzerinden önerilir.
- PR'lar birleştirilmeden önce incelenmelidir.
- Test ve kod kalitesi kontrolleri GitHub Actions ve SonarQube Cloud'da çalışır.

## Geliştirme Durumu

Backend API'si, oyunlaştırma motoru ve web uygulaması birlikte çalışıyor: web, verinin tek kaynağı olarak backend'i kullanıyor. [Özellikler](#özellikler) altındakiler kullanılabilir durumda; [Planlanan](#planlanan) altındakiler henüz yapılmadı.

## Backend API

FastAPI backend'i [`app/`](app/) klasöründedir ve şunları sağlar:

- **Kitap kataloğu:** liste, tek kitap (UUID ya da slug), Türkçe duyarlı arama, yönetici için ekleme/düzenleme ve Google Books'tan içe aktarma
- **Google Books:** arama, içe aktarma, katalogla eşleştirme ve arama hız sınırı
- **Üyelik:** kayıt, giriş, oturumlar, profil ve ayrı yönetici girişi (`users.role`)
- **Okuma rafları:** `/api/v1/users/me/books`
- **Oyunlaştırma:** okuma kaydı (`POST /api/v1/reading-logs`), profil (`/api/v1/gamification/me`) ve liderlik tablosu (`/api/v1/leaderboard`)
- **Quiz ve yorumlar:** `/api/v1/quiz`, `/api/v1/comments`
- **Arkadaşlık:** istek gönderme/kabul/ret/geri çekme, arkadaş listesi, kullanıcı arama, hareketler ve engelleme
- **Yönetim paneli:** istatistikler, üyeler, oturumlar, sorular ve yorumlar (`/api/v1/admin/...`)

Kurulum: bkz. [Kurulum](#kurulum). Ayarlar ortam değişkenlerinden okunur; bkz. [`.env.example`](.env.example). Belgeler:

| Belge | İçerik |
|---|---|
| [docs/06](docs/06_books_api_contract.md) | Kitap API sözleşmesi |
| [docs/07](docs/07_books_srd.md) | Kitap modülü gereksinimleri (SRD) |
| [docs/08](docs/08_books_backend.md) | Kurulum, ortam değişkenleri, web ve gamification ekiplerine notlar |
| [docs/09](docs/09_users_and_auth_proposal.md) | `users` tablosu ve kimlik doğrulama seçenekleri (D1–D5 kararları) |
| [docs/10](docs/10_users_auth_api.md) | Üyelik ve oturum API'si, web üyelerinin taşınması |
| [docs/11](docs/11_reading_shelves.md) | Okuma rafları API'si |
| [docs/13](docs/13_friends_api.md) | Arkadaşlık API sözleşmesi: veri modeli, kurallar ve uçlar |
| [docs/14](docs/14_friends_ai_log.md) | Arkadaşlık modülünde yapay zeka kullanımı |
| [docs/15](docs/15_quiz_comments_gamification_api.md) | Quiz, yorum, yönetim paneli, arkadaş akışı ve oyunlaştırma okuma API sözleşmesi |
| [docs/AI_DEVELOPMENT_LOG.md](docs/AI_DEVELOPMENT_LOG.md) | Yapay zekâ destekli geliştirme günlüğü |

## Oyunlaştırma Motoru (Gamification)

Saf Python oyunlaştırma çekirdeği [`app/core/gamification/`](app/core/gamification/) altındadır (yalnızca standart kütüphane kullanır, tüm parametreler [`config/gamification.yaml`](config/gamification.yaml) dosyasından yüklenir) ve FastAPI backend'ine (`POST /api/v1/reading-logs`) ile PostgreSQL/SQLite deposuna (`app/services/gamification/`) bağlıdır:

- **XP ve Suistimal Koruması:** kademeli azalan getiri (1,0 / 0,5 / 0,1 XP/sayfa), günlük 200 XP taban tavanı, oturum bölmeden bağımsız kümülatif hesaplama, günlük hedef bonusu (+15 XP), kitap bitirme (%20, en fazla 200 XP) ve quiz XP'si (+5 XP/doğru, kitap başına bir kez)
- **Streak ve Freeze:** günlük 10 sayfa eşiği, haftalık 1 freeze kredisi (Pazartesi yenilenir), gece kuşu toleransı (yerel 00:00–02:59) ve streak çarpanları (+%10 / +%15 / +%25)
- **Seviye ve Rozetler:** tam sayı kuadratik seviye eğrisi (`100 * (L - 1)^2`) ve 8 idempotent rozet (`badge_evaluator.py`)
- **Kalite ve Simülasyon:** %100 test kapsamı, SonarQube karmaşıklık kapısı (`<= 10`) ve yeniden üretilebilir Monte Carlo simülatörü (`python -m app.core.gamification.simulator --all`)

```bash
python -m pytest tests/test_gamification --cov=app.core.gamification --cov=app.services.gamification --cov=app.api.v1
```

Oyunlaştırma belgeleri:

| Belge | İçerik |
|---|---|
| [docs/01](docs/01_xp_and_levels.md) & [docs/02](docs/02_streaks_and_freezes.md) | XP, seviye, streak ve freeze şartnameleri |
| [docs/03](docs/03_mathematical_modeling.md) & [docs/04](docs/04_database_schema_contract.md) | Matematiksel modelleme, Monte Carlo analizi ve DB/API sözleşmesi |
| [docs/05](docs/05_edge_case_matrix.md) & [docs/12](docs/12_backend_integration_guide.md) | Uç durum matrisi ve backend entegrasyon kılavuzu |
| [docs/16](docs/16_badges_and_quality_gate.md) | Rozet şartnamesi ve SonarQube kalite kapısı raporu |
| [docs/GAMIFICATION_FINAL_REPORT.md](docs/GAMIFICATION_FINAL_REPORT.md) | 7 haftalık final teslim raporu ve ekonomi dengeleme özeti |

## Ders

AI-Based Development — [Dersin GitHub Reposu](https://github.com/buraksenyurt/ai-based-development-lecture)
