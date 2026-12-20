# Ayraç (web)

Kitap özetleri, sohbetler, meydan okuma soruları, düello ve rozetlerle bir okuma platformu. BookReads takımının **Yapay Zekâ Destekli Geliştirme** dersi projesinin web uygulaması.

> Bu klasör, takım reposunun içinde bağımsız çalışan bir Next.js uygulamasıdır. Geliştirme sürecinin adım adım anlatımı [docs/SUREC.md](docs/SUREC.md) dosyasındadır.


## Çalıştırma

Gereken: Node.js 18.18 veya üstü (22 LTS önerilir) ve Python 3.10 veya üstü. Web komutları **bu klasörde (`web/`)** çalıştırılır; repo kökünde `package.json` yoktur. Repoyu ZIP olarak indirdiyseniz önce açılan klasörün içindeki `web` klasörüne girin.

Web kendi verisini tutmaz; çalışan bir backend'e (FastAPI) ihtiyaç duyar. Önce backend'i **repo kökünde** kurup başlatın (ayrıntı: ana [README.md](../README.md#backend-api)):

```bash
python -m pip install -r requirements.txt
alembic upgrade head                 # tabloları oluşturur (varsayılan SQLite, PostgreSQL için DATABASE_URL)
python -m app.scripts.seed_books     # başlangıç kitapları
python -m app.scripts.seed_content   # başlangıç soruları ve yorumları
uvicorn app.main:app                 # http://127.0.0.1:8000
```

Sonra web'i başlatın:

```bash
cd web
cp .env.example .env.local           # BACKEND_URL'i backend'in adresine göre ayarlayın
npm install
npm run dev
```

- Site: http://localhost:3000
- Giriş / üye ol: http://localhost:3000/giris
- Yönetim paneli: http://localhost:3000/yonetim

**Yönetici hesabı:** Önce sitede normal bir üye olun. Sonra repo kökünde o üyeye yönetici rolü verin:

```bash
python -m app.scripts.users set-role kullanici-adi admin
```

Yönetim paneline aynı kullanıcı adı ve şifreyle girilir. Rolü geri almak için `set-role kullanici-adi member`.

## Kullanılan araçlar

| Alan | Araç |
| --- | --- |
| Çatı | Next.js 15 (App Router), React 19, TypeScript |
| Backend | FastAPI (repo kökündeki `app/`); bağlantı adresi `BACKEND_URL` |
| Stil | Tailwind CSS 4 (tüm renkler ve iki tema `app/globals.css` içinde) |
| Animasyon | Motion (`motion/react`), saf CSS animasyonları, canvas-confetti |
| İkonlar | lucide-react |
| Çizimler | Elle yazılmış SVG (maskot ve kitap kapakları, görsel dosyası yok) |
| Güvenlik | Şifre özetleme (scrypt) ve oturum anahtarları backend'de. Web, oturum anahtarını httpOnly çerezde tutar ve backend'e `Authorization: Bearer` olarak iletir. Nonce'lu CSP |
| Test | Node.js ile yazılmış uçtan uca test betiği (`tests/e2e.mjs`) |
| **Yapay zekâ** | **Claude Code (Anthropic)**: kodlama asistanı |

### Yapay zekâ nasıl kullanıldı?

Ders kapsamında geliştirme, **Claude Code** ile yapay zekâ destekli olarak yapıldı. İş bölümü şöyleydi:

- **Takım üyesi (insan):** Ne yapılacağına, tasarımın yönüne, önceliklere ve kabul kararlarına karar verdi. Örnekler: "daha samimi bir ton", "şifre girilirken komik bir animasyon", "quiz kesintisiz ilerlesin". Sonuçları kontrol edip hata bildirdi, örneğin maskotun yanındaki görsel bozukluğu fark etti.
- **Yapay zekâ:** Önerilen çözümü planladı, kodu yazdı, güvenlik önlemlerini tasarladı, testleri yazıp çalıştırdı. Bulduğu hataları düzeltti ve süreci belgeledi.
- Önemli kararlarda (üyelik bilgileri, misafirlerin yetkileri, GitHub iş akışı) seçenekler sunuldu ve karar takım üyesine bırakıldı.

Yapay zekânın birlikte yazdığı commit'lerde `Co-Authored-By: Claude` satırı bulunur.

## Özellikler

- **Kitaplar:** Kısa özet, ana fikirler ve sohbet sekmesi. Kategoriye göre filtreleme ve arama.
- **Kitap arama (`/kitaplar/ara`):** Katalogda ve Google Books'ta arama. Google sonucu katalogda varsa "Katalogda var" olarak işaretlenir.
- **Raflar (`/raflarim`):** Kitabı "Okuyacağım", "Okuyorum" ya da "Okudum" rafına koyma. Kitap sayfasındaki düğmelerle de yapılır.
- **Günlük okuma kaydı:** "Okuyorum" rafındaki kitap için bugün okunan sayfa sayısı girilir. Sonuçta kazanılan XP, seri ve yeni rozetler gösterilir. Kitap bitince "Okudum" rafına taşınır.
- **Meydan okuma:** Süreli sorular. Doğru şık yeşil, yanlış şık kırmızı yanar ve sonraki soruya kendiliğinden geçilir. Puan sunucuda hesaplanır.
- **XP, seri ve rozetler:** Backend'in oyunlaştırma motorundan gelir. Seri yalnızca okumayla ilerler; quiz seriyi etkilemez. Quiz XP'si her kitap için bir kez, ilk bitirilen turda verilir; sonraki turlar puan gösterir ama XP vermez.
- **Düello:** Aynı sorular, aynı anda. Rakip şimdilik bilgisayar. Düello ve tek kişilik meydan okuma aynı kitap için aynı XP hakkını paylaşır.
- **Üyelik:** "Sayfa çeviren" giriş ekranı:
  - Maskot kullanıcı adını defterine yazar.
  - Şifre girilirken sayfanın arkasına saklanır.
  - "Şifreyi göster"e basınca sayfanın köşesini kıvırıp gizlice bakar.
  - Şifre güçlendikçe sayfayı mühürler.
- **Profil, sıralama, ayarlar:**
  - Açık, koyu ve sistem teması.
  - "Animasyonları azalt" seçeneği.
  - Avatar rengi ve simgesi.
- **Arkadaşlar (`/arkadaslar`):**
  - Kullanıcı adıyla okur arayıp arkadaşlık isteği gönderme; gelen isteği kabul etme veya reddetme; gönderilen isteği geri çekme.
  - Arkadaş kartlarında seviye, haftalık XP, seri ve son bitirilen meydan okuma; "Son hareketler" akışı.
  - Karşılıklı istek otomatik kabul edilir. Arkadaşlıktan çıkma onay ister.
- **Yönetim paneli:** Kitap, soru, yorum ve üye yönetimi. Google Books'tan kitap arayıp kataloğa aktarma (`/yonetim/kitaplar/google`). Açık oturumlar.

Ziyaretçiler siteyi gezip özetleri okuyabilir. **Meydan okuma, düello, raflar ve yorum için üyelik gerekir.**

## Klasör yapısı

```
app/
  (auth)/          Giriş ve üye ol ekranı (kitap + maskot); actions.ts: giriş/kayıt/çıkış
  (site)/          Herkese açık sayfalar (ana sayfa, kitaplar, meydan okuma, düello, sıralama, profil, ayarlar)
  (site)/raflarim/      Raflar ve günlük okuma kaydı
  (site)/kitaplar/ara/  Katalog ve Google Books araması
  (site)/arkadaslar/    Arkadaş sayfası ve eylemleri (istek, kabul, ret, geri çek, çıkar, ara)
  yonetim/         Yönetim paneli; actions.ts: panel eylemleri (hepsi oturum kontrolü yapar)
  yonetim/(panel)/kitaplar/google/  Google Books'tan kitap aktarma
  actions.ts       Quiz turu, yorum, profil, raf ve okuma kaydı eylemleri (üye oturumu ister)
components/        Arayüz bileşenleri (auth/: giriş ekranı, admin/: panel)
lib/
  server/          SADECE SUNUCU: backend API istemcisi (api.ts) ve sunucu tarafı işlemler (oturum, quiz, raflar, yönetim, doğrulama, hız sınırı)
  data/            Rozet görünümleri, örnek oyuncular (düello), yaygın şifre listesi
  password-strength.ts, safe-redirect.ts, settings.ts, shelves.ts   Hem tarayıcı hem sunucuda kullanılan kurallar
middleware.ts      Her istekte CSP nonce'u ve panel yönlendirmesi
tests/             Uçtan uca testler
docs/SUREC.md      Geliştirme süreci
```

Verinin tek kaynağı backend'dir; web hiçbir veriyi kendisi saklamaz. Web, backend'e yalnızca sunucu tarafından bağlanır; tarayıcı backend'i hiç görmez.

**Eski veriyi taşıma:** Web'in eski sürümünden kalan bir `web/data/ayrac-db.json` dosyanız varsa üyeleri (şifreleriyle), panelden eklenen kitapları, soruları, yorumları ve arkadaşlıkları repo kökünde backend'e aktarabilirsiniz. Önce deneme modunda ne olacağını görün, sonra gerçek aktarımı yapın:

```bash
python -m app.scripts.import_web_data web/data/ayrac-db.json --dry-run
python -m app.scripts.import_web_data web/data/ayrac-db.json
```

Komutu tekrar çalıştırmak bir şeyi iki kez eklemez. XP, seri ve rozetler taşınmaz; oyun verisi sıfırdan başlar.

## Güvenlik

Backend tarafından yapılanlar:

- **Şifreler:** scrypt ile özetlenir, düz metin hiçbir yerde saklanmaz. Üye şifresi en az 10 karakter olmalı. Yaygın şifreler, sadece rakamdan oluşan ve kullanıcı adını ya da e-postayı içeren şifreler reddedilir.
- **Oturumlar:** 256 bit rastgele anahtar. Veritabanında yalnızca SHA-256 özeti tutulur. Yönetici ve üye oturumları birbirinden ayrıdır; yönetici girişi yalnızca yönetici rolü olan üyelere açıktır.
- **Kaba kuvvet ve hesap tespiti:** Hatalı girişler IP, kullanıcı adı ve toplam sayıya göre sınırlanır. Hata mesajı hesabın var olup olmadığını belli etmez.
- **Hile koruması:** Doğru cevaplar tarayıcıya hiç gönderilmez. Süre sunucu saatiyle ölçülür, puanı sunucu hesaplar. Sıra atlanamaz ve aynı soru iki kez puanlanmaz.
- **Yetki:** Yönetim uçları yönetici rolü, quiz, yorum, raf ve okuma kaydı uçları üye oturumu ister.

Web'in görevleri:

- **Çerezler:** Oturum anahtarı `HttpOnly` çerezde durur; tarayıcıdaki JavaScript okuyamaz.
  - Yönetici çerezi: `SameSite=Strict`.
  - Üye çerezi: `SameSite=Lax`.
  - Canlıda `Secure` ve `__Host-` önekli.
- **Yetki:** Her panel sayfası ve eylemi oturumu sunucuda yeniden doğrular.
- **XSS:** Nonce tabanlı CSP ve React'in otomatik kaçışlaması. Stile giren değerler (ör. renkler) yalnızca izin verilen biçimde kabul edilir.
- **CSRF ve yönlendirme:** Başka sitelerden gelen form gönderimleri reddedilir. Giriş sonrası yalnızca site içi adreslere yönlendirilir.
- **Güvenlik başlıkları:** X-Frame-Options, nosniff, Referrer-Policy, Permissions-Policy, COOP; canlıda HSTS.

## Testler

Uçtan uca testler gerçek HTTP istekleriyle siteyi ve arkasındaki backend'i dener: güvenlik başlıkları, kayıt ve giriş kuralları, hile denemeleri, raflar ve okuma kaydı, arkadaşlık, yetki ayrımı, yönetim paneli formları, Google Books aktarımı ve kaba kuvvet koruması. **Son çalıştırma: 141 testin 141'i geçti.**

```bash
npm run test:e2e
```

Python ve backend paketlerinin kurulu olması gerekir (`python -m pip install -r requirements.txt`, repo kökünde). Betik Python'u `PYTHON` ortam değişkeninden, yoksa repo kökündeki `.venv`'den, yoksa `PATH`'ten bulur.

Tek komut yeter; sunucuları elle açmanız ve şifre girmeniz gerekmez. `tests/run-e2e.mjs` testi yalıtılmış bir ortamda çalıştırır:

- Geçici bir SQLite veritabanı açar (`E2E_DATABASE_URL` verilirse o kullanılır; içindeki veri testte değişir, gerçek bir veritabanı vermeyin). Migration'ları ve başlangıç verisini (`seed_books`, `seed_content`) yükler.
- Boş portlarda kendi backend'ini (`uvicorn`) ve ayrı derleme klasörüyle (`.next-e2e`) web sunucusunu açar; `npm run dev` açıkken de çalışır. Hız sınırları her çalıştırmada sıfırdan başlar.
- Test yöneticisini backend API'siyle üye olarak kaydeder ve `set-role` ile yönetici yapar.
- Google Books yerine yerel bir sahte sunucu kullanır. `E2E_GOOGLE=real` gerçek Google'ı dener, `E2E_GOOGLE=off` Google testlerini atlar.
- Test bitince sunucular kapatılır ve geçici klasör silinir. `tests/e2e.mjs` doğrudan çalıştırılırsa gerçek veriyi korumak için reddedilir.
- Son adımda kaba kuvvet korumasını denediği için test sunucusunda admin girişi kilitlenir; bu yalnızca o geçici sunucuyu etkiler.

Tip denetimi: `npm run typecheck`

## Bilinen sınırlar

- E-posta doğrulama ve "şifremi unuttum" için bir e-posta servisi gerekiyor.
- Düellodaki rakip şimdilik bilgisayar.
- Backend kapalıyken site çalışmaz: ana sayfa, kitap listesi ve kitap sayfaları hata sayfası gösterir; formlar "Sunucuya şu anda ulaşılamıyor" uyarısı verir.
- Hız sınırı bellekte tutulduğu için tek sunucu için geçerli (web'de ve backend'de).
- Canlıya çıkarken HTTPS ve önünde bir ters vekil (reverse proxy) gerekir.
