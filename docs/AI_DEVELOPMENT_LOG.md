# BookReads — Yapay Zekâ Destekli Geliştirme Günlüğü

## 1. Amaç

Bu belge, BookReads projesinde yapay zekâ araçlarının yazılım geliştirme sürecine nasıl dahil edildiğini, karşılaşılan teknik sorunları ve uygulanan doğrulama yöntemlerini kayıt altına almak amacıyla hazırlanmıştır.

Projede yapay zekâ yalnızca kod üretmek için değil; gereksinimlerin anlaşılması, API tasarımı, test senaryolarının hazırlanması, hata analizi ve kod kalitesinin iyileştirilmesi için de kullanılmaktadır.

Geliştirme sürecinde **anla → planla → uygula → test et → doğrula** yaklaşımı benimsenmektedir.

## 2. Kullanılan Araçlar

| Araç | Kullanım amacı |
|---|---|
| ChatGPT | Teknik rehberlik, API tasarımı, test senaryoları ve hata analizi |
| GitHub | Sürüm kontrolü, branch yönetimi ve Pull Request incelemeleri |
| GitHub Actions | Otomatik testler ve CI kontrolleri |
| Pytest | Birim ve API entegrasyon testleri |
| Ruff | Python kod kalitesi, import sıralaması ve statik kontroller |
| Alembic | Veritabanı şema değişikliklerinin yönetimi |

**Planlanan araç:** SonarQube ile teknik borç, bakım kolaylığı ve kod kalitesinin ayrıca ölçülmesi.

## 3. Geliştirme Kaydı — A1 Reading Shelves

**Tarih:** 12–14 Aralık 2026

**Modül:** Kişisel Okuma Rafları

**Pull Request:** [PR #25](https://github.com/zeynepakrds/book-reads/pull/25)

### 3.1. Gereksinim ve API tasarımı

Kullanıcıların kitapları `want`, `reading` ve `read` durumlarıyla kişisel raflarında takip edebilmesi hedeflendi.

ChatGPT desteğiyle API sözleşmesi, veritabanı ilişkileri, durum geçişleri ve test senaryoları üzerinde çalışıldı.

GET, PUT ve DELETE endpoint'leri için beklenen davranışlar tanımlandı. API sözleşmesi ekip içi değerlendirmeye sunuldu.

### 3.2. Uygulama

FastAPI ve SQLAlchemy kullanılarak okuma rafları geliştirildi.

- Kullanıcı ve kitap arasında `user_books` ilişki tablosu oluşturuldu.
- Alembic migration'ı hazırlandı.
- Kullanıcının kendi kitaplarını listeleyen GET endpoint'i geliştirildi.
- Kitap ekleme ve durum güncelleme için PUT endpoint'i yazıldı.
- Kitapları raftan çıkarmak için DELETE endpoint'i geliştirildi.
- Kimlik doğrulama ve kullanıcı bazlı veri izolasyonu uygulandı.

### 3.3. Karşılaşılan sorunlar ve çözümler

| Sorun | AI destekli inceleme ve uygulanan çözüm | Doğrulama |
|---|---|---|
| Testlerde UUID tür uyuşmazlığı | API'den gelen string ID, UUID nesnesine dönüştürüldü. | Pytest |
| PUT isteğinin `404` döndürmesi | FastAPI OpenAPI kayıtları incelendi; eksik route tanımı tespit edilip eklendi. | API testi |
| Circular import hatası | Pydantic şema dosyasının kendisini import ettiği belirlendi ve kaldırıldı. | Import ve endpoint kontrolü |
| Eksik pytest fixture bağımlılıkları | Test altyapısındaki bağımlılıklar incelenerek gerekli fixture'lar eklendi. | Pytest |
| Ruff `I001` hataları | GitHub Actions logları incelendi ve dört dosyanın import sıralaması Ruff ile düzeltildi. | Ruff ve GitHub CI |

### 3.4. Test ve doğrulama

A1 Reading Shelves için 17 test oluşturuldu.

Testlerde kimlik doğrulama, kullanıcı izolasyonu, raf işlemleri, tarih kuralları, filtreleme, sayfalama ve veritabanı kısıtları kontrol edildi.

**Yerel test sonucu:**
- 1080 test başarılı
- 1 test atlandı
- 1 uyarı

**GitHub CI sonucu:**
- Books API CI başarılı
- Gamification CI başarılı

Bu kontroller, yapay zekâ desteğiyle hazırlanan kodun otomatik testler ve statik analiz aracılığıyla doğrulanmasına yardımcı oldu.

## 4. Öğrenilen Dersler

A1 geliştirme sürecinden çıkarılan başlıca sonuçlar:

1. Yapay zekâdan alınan öneriler doğrudan kabul edilmek yerine mevcut proje mimarisiyle karşılaştırılmalıdır.
2. Kodun sözdiziminin doğru olması, endpoint'in işlevsel olarak doğru çalıştığını garanti etmez.
3. Birim ve entegrasyon testleri farklı hata türlerini ortaya çıkarabilir.
4. Yerel testler başarılı olsa bile GitHub CI ek kalite sorunları tespit edebilir.
5. Pull Request ve kod inceleme süreçleri, ekip içinde yapılan değişikliklerin denetlenebilir olmasını sağlar.

## 5. Sonraki Çalışmalar

- [ ] SonarQube analizi yapılarak ilk kod kalitesi raporunun hazırlanması
- [ ] Test coverage ölçümünün raporlanması
- [ ] A2 Reading Logs geliştirme sürecinin belgelenmesi
- [ ] A3 geliştirme sürecinin belgelenmesi
- [ ] Güvenlik analizlerinin kayıt altına alınması
- [ ] AI kullanımının katkıları, sınırlamaları ve insan denetiminin final sunumunda açıklanması

## 6. Sonuç

A1 Reading Shelves çalışmasında yapay zekâ, yazılım geliştirme sürecini destekleyen bir yardımcı olarak kullanılmıştır.

Kodun davranışı otomatik testlerle, biçimsel kalitesi Ruff ile ve proje entegrasyonu GitHub Actions üzerinden kontrol edilmiştir.

Bu yaklaşımın amacı yalnızca çalışan özellikler geliştirmek değil, geliştirilen kodun anlaşılabilir, test edilebilir ve sürdürülebilir olmasını sağlamaktır.