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

## Planlanan Özellikler

- Google Books API ile kitap arama
- Kitapları okuma listelerine ayırma
- Okuma ilerlemesini takip etme
- Okuma etkinlikleriyle XP kazanma
- Günlük veya haftalık okuma serileri (streak) oluşturma
- Kitaplarla ilgili quizleri çözme
- Kişisel okuma istatistiklerini görüntüleme

Bu özellikler şu an **planlama aşamasındadır** ve proje boyunca aşamalı olarak geliştirilecektir.

## Önerilen Teknolojiler

| Katman | Teknoloji |
|---|---|
| Backend | Python / FastAPI |
| Frontend | React (değerlendirme aşamasında) |
| Veritabanı | PostgreSQL |
| Harici API | Google Books API |
| Test | pytest ve frontend test araçları |
| Kod Kalitesi | SonarQube Cloud ([rapor](https://sonarcloud.io/summary/overall?id=zeynepakrds_book-reads)), ruff |
| Takım Çalışması | GitHub Issues, Pull Requests, GitHub Actions |

Son platform ve mimari kararları ekip tarafından verilecektir.

## Takım Çalışma Düzeni

- `main` branch'i projenin kararlı sürümünü temsil eder.
- Her görev için bir GitHub Issue oluşturulması hedeflenir.
- Özellikler ayrı branch'lerde geliştirilecektir.
- Değişiklikler Pull Request (PR) üzerinden önerilecektir.
- PR'lar birleştirilmeden önce başka bir ekip üyesi tarafından incelenmelidir.
- Test ve kod kalitesi kontrolleri geliştirme sürecinde aşamalı olarak eklenecektir.

## Geliştirme Durumu

Proje şu anda planlama ve ilk kurulum aşamasındadır. Kitap kataloğu, Google Books entegrasyonu ve üyelik için backend API'si hazırdır (bkz. [Backend API](#backend-api)).

Web uygulaması [`web/`](web/) klasöründedir (Next.js). `npm install` ve `npm run dev` komutları **`web/` içinde** çalıştırılır; ayrıntı için [web/README.md](web/README.md).

Mimari kararlar, kurulum yönergeleri, test sonuçları ve uygulama ekran görüntüleri proje geliştikçe eklenecektir.

## Backend API

FastAPI backend'i [`app/`](app/) klasöründedir ve şunları sağlar:

- **Kitap kataloğu:** liste, tek kitap (UUID ya da slug), Türkçe duyarlı arama, yönetici için ekleme/düzenleme ve Google Books'tan içe aktarma
- **Google Books:** arama, içe aktarma, katalogla eşleştirme ve arama hız sınırı
- **Üyelik:** kayıt, giriş, oturumlar, profil ve ayrı yönetici girişi (`users.role`)
- **Arkadaşlık:** istek gönderme/kabul/ret/geri çekme, arkadaş listesi, kullanıcı arama ve engelleme

Repo kök klasöründe çalıştırılır (Python 3.10+):

```bash
python -m pip install -r requirements-dev.txt
alembic upgrade head              # tabloları oluşturur (varsayılan SQLite, PostgreSQL için DATABASE_URL)
python -m app.scripts.seed_books  # 8 başlangıç kitabını ekler
uvicorn app.main:app --reload     # API belgeleri: http://127.0.0.1:8000/docs
python -m pytest tests/test_books # testler
```

Ayarlar ortam değişkenlerinden okunur; bkz. [`.env.example`](.env.example). Belgeler:

| Belge | İçerik |
|---|---|
| [docs/06](docs/06_books_api_contract.md) | Kitap API sözleşmesi |
| [docs/07](docs/07_books_srd.md) | Kitap modülü gereksinimleri (SRD) |
| [docs/08](docs/08_books_backend.md) | Kurulum, ortam değişkenleri, web ve gamification ekiplerine notlar |
| [docs/09](docs/09_users_and_auth_proposal.md) | `users` tablosu ve kimlik doğrulama seçenekleri (D1–D5 kararları) |
| [docs/10](docs/10_users_auth_api.md) | Üyelik ve oturum API'si, web üyelerinin taşınması |
| [docs/13](docs/13_friends_api.md) | Arkadaşlık API sözleşmesi: veri modeli, kurallar ve uçlar |
| [docs/14](docs/14_friends_ai_log.md) | Arkadaşlık modülünde yapay zeka kullanımı |

## Oyunlaştırma Motoru (Gamification)

Saf Python oyunlaştırma çekirdeği [`app/core/gamification/`](app/core/gamification/) altındadır (yalnızca standart kütüphane kullanır, tüm parametreler [`config/gamification.yaml`](config/gamification.yaml) dosyasından yüklenir) ve FastAPI backend'ine (`POST /api/v1/reading-logs`) ile PostgreSQL/SQLite deposuna (`app/services/gamification/`) bağlıdır:

- **XP ve Suistimal Koruması:** kademeli azalan getiri (1,0 / 0,5 / 0,1 XP/sayfa), günlük 200 XP taban tavanı, oturum bölmeden bağımsız kümülatif hesaplama, günlük hedef bonusu (+15 XP), kitap bitirme (%20, en fazla 200 XP) ve quiz XP'si (+5 XP/doğru)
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
