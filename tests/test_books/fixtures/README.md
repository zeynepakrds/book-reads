# Google Books örnek yanıtları

Testler gerçek ağ çağrısı yapmaz (docs/06 Bölüm 4, kural 5). Bu dosyalar
Google Books API v1 `volumes` yanıt biçiminde **elle hazırlanmış** örneklerdir;
kimlikler ve ISBN'ler temsilidir (ISBN'lerin sağlama hanesi geçerlidir).

| Dosya | İçerik |
|---|---|
| `search_orwell.json` | 3 sonuç: tam kayıt, eksik alanlı kayıt, başlıksız (atlanmalı) kayıt |
| `volume_full.json` | Tüm alanları dolu tek cilt (HTML açıklama, `http://` kapak, `&edge=curl`) |
| `volume_sparse.json` | Yazar, sayfa ve ISBN'i eksik/hatalı tek cilt |
| `search_isbn.json` | `isbn:` sorgusunun tek sonuçlu yanıtı |
| `error_429.json` | Kota aşımı gövdesi |
| `error_403_daily_limit.json` | Günlük kota (403 `dailyLimitExceeded`) gövdesi |

Gerçek bir anahtarla yeni örnek kaydederken yanıttaki `key` içeren adresleri
ve kişisel verileri temizleyin; anahtar asla dosyaya yazılmaz.
