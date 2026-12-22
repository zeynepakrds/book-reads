# Arkadaşlık modülünde yapay zeka kullanımı

Ders, projede kullanılan yapay zeka araçlarının ve kullanım şeklinin açıkça
belgelenmesini istiyor. Bu belge arkadaşlık modülü için o dökümdür.

## Kullanılan araç

| Araç | Sürüm | Nerede |
|---|---|---|
| Claude (Anthropic) | Opus 5.5 | Sözleşme, kod, test ve belgelerin taslağı |

Projede yapay zeka **aracı olarak** kullanıldı: üretilen kod doğrudan depoya
girmedi, her parça gözden geçirildi ve düzeltildi. Arkadaşlık modülünde ürünün
içinde çalışan bir yapay zeka entegrasyonu yoktur; o tarafta gamification ve
quiz modülleri kendi dokümanlarına bakar.

## Nasıl çalışıldı

1. **Önce sözleşme.** Kod yazılmadan `docs/13_friends_api.md` hazırlandı: veri
   modeli, kurallar, uçlar ve hata kodları. Kurallar web tarafındaki mevcut
   `web/lib/server/friends.ts` dosyasından çıkarıldı. Saatlik istek sınırı o
   dosyada değil `web/app/(site)/arkadaslar/actions.ts` içinde olduğu için ilk
   taşımada gözden kaçtı, incelemede eklendi (aşağıdaki tabloya bakın).
2. **Küçük parçalar halinde üretim.** Ders notlarındaki "projeyi bir seferde
   değil küçük parçalar halinde ürettir" önerisi izlendi: kurallar, veritabanı,
   servis, uçlar ve testler ayrı adımlarda yazıldı ve her adım ayrı commit oldu.
3. **Her adımda doğrulama.** Testler yerelde SQLite ile, CI'da ayrıca
   PostgreSQL ile çalıştırıldı. Lint (ruff) her adımda koşuldu.

## Yapay zekanın bulduğu, insanın karar verdiği yerler

- **Çift sıralaması veritabanına taşındı.** Web'de "her çift için tek satır"
  kuralı yalnızca uygulama kodundaydı. Aynı anda gelen iki istek bu kuralı
  delebilirdi. Karar: kuralı `chk_friendships_order` ve `uq_friendships_pair`
  kısıtlarıyla veritabanına da koymak. `tests/test_friends/test_constraints.py`
  bunu ham SQL ile sınar.
- **Engelleme eklendi.** Web'de yoktu. Tasarım kararı: engel, çiftin satırını
  `blocked` yapar ve engelin kimin koyduğu karşı tarafa sızdırılmaz.
- **Yetkisiz erişimde 404.** Başkasının kaydına dokunmaya çalışan 403 değil 404
  alır; aksi hâlde kaydın var olduğu bilgisi sızardı.

## Üretilen kodda düzeltilen hatalar

| Hata | Nasıl bulundu | Düzeltme |
|---|---|---|
| Kayıt aramasında kullanıcı nesnesi, kimliği yerine SQL'e verilmişti | Uç testleri (11 test düştü) | `fix(friends): look up friendship rows by user id instead of user object` |
| Arkadaş sınırı yalnızca isteği gönderende kontrol ediliyordu | Sınır testleri yazılırken fark edildi | Sınır iki taraf için de ve kabul anında da kontrol ediliyor |
| Aramada `_` SQL jokeri sayılıyordu: `a_b` araması `axb…` adlarını da getiriyordu | PR #30 incelemesi (ekip üyesi) | `startswith(..., autoescape=True)` |
| Seni engelleyen okuru engellemeye çalışınca "zaten engelledin" deniyordu | PR #30 incelemesi (ekip üyesi) ve yapay zekâ destekli gözden geçirme | Engelden söz etmeyen genel mesaj |
| Hesabı pasifleşen okurun engeli kaldırılamıyordu | Yapay zekâ destekli gözden geçirme | Engel kaldırmada pasif hesaplar da bulunuyor |
| Web'deki saatte 20 istek sınırı API'ye taşınmamıştı | Web koduyla karşılaştırma | Üye başına sınır ve `Retry-After` başlığı |
| Engelleme, aynı anda gelen bir istekle çakışınca 500 dönüyordu | Düzeltmeler sırasında yazılan yarış testi | Var olan satır engele çevriliyor |
| Test donanımı, kayıt hız sınırına takılıyordu | Çok üyeli arama testi | Sınır yalnızca bu testlerde kapatıldı; kendi testleri yerinde duruyor |

## Güvenlik gözden geçirmesi

Ders notlarındaki "Aman Dikkat" listesi bu modülde şöyle karşılandı:

- Üretilen kod SQL injection açısından gözden geçirildi: tüm sorgular SQLAlchemy
  ile parametreli yazıldı, dizi birleştirmeyle SQL kurulmadı.
- Yanıtlarda e-posta, iç kimlik ve şifre özeti yok; şemalar bunu alan alan
  sınırlıyor ve testler alan kümesini doğruluyor (`test_yanitta_eposta_ve_ic_kimlik_yok`).
- Gizli bilgi (anahtar, parola) koda ya da ayar dosyasına yazılmadı; bu modül
  yeni bir ortam değişkeni getirmiyor.
- Yetki kontrolü her uçta oturumdan okunur; istemciden gelen kimliğe güvenilmez.

## Arkadaş sıralaması (A6, PR #44)

**Araç:** Claude Code (Claude Sonnet). Sözleşme maddesi (`docs/15`), backend,
web sekmesi ve testler yapay zekâya yazdırıldı. Doğrulama: pytest, web uçtan uca
testleri, tip kontrolü, CI (PostgreSQL ve SonarQube Cloud dahil).

**Yapay zekâ nerede eksik kaldı:** İlk sürümde testler ve CI yeşildi, yapay zekâ
işi "hazır" olarak bildirdi. Ekip üyesinin PR incelemesi şunları yakaladı:

| Eksik | Neden testler yakalamadı | Düzeltme |
|---|---|---|
| Arkadaş listesi ilk 50 kişiyle sınırlıydı (arkadaş sınırı 200) | Testlerde 50'den fazla üye yok | Web tüm sayfaları çekiyor |
| Web listeyi yalnızca XP'ye göre yeniden sıralıyordu; eşitlikte K4 kuralı bozulabiliyordu (A6'dan önceki koddan kalma) | K4 yalnızca backend'de test ediliyordu | Web backend'in sırasını kullanıyor |
| E2E testi yalnızca sekmenin görünürlüğüne bakıyordu | Listelenen kişiler doğrulanmıyordu | İki görünümde üyeler doğrulanıyor |
| Yeni kod kapsamı %90 hedefinin altındaydı (%83,3) | Kapsam yerelde ölçülmemişti | Eksik iki kontrol için birim testi |

**Sınır:** Sekmeye tıklayarak geçiş ve 50'den fazla arkadaşla sayfalama
otomatik test edilmiyor.

**Ders:** Testlerin geçmesi, özelliğin eksiksiz olduğunu göstermiyor; sınır
değerleri (200 arkadaş, eşit XP) ayrıca sorulmalı.
