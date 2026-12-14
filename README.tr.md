[🇹🇷 Türkçe](README.tr.md) | [🇬🇧 English](README.md)

# BookReads 📚

![Books API CI](https://github.com/zeynepakrds/book-reads/actions/workflows/books-api-ci.yml/badge.svg)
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
| Kod Kalitesi | SonarQube |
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

## Ders

AI-Based Development — [Dersin GitHub Reposu](https://github.com/buraksenyurt/ai-based-development-lecture)
