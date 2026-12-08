# BookReads Gamification Şartnamesi — Bölüm 2: Streak, Zaman ve Dondurma

**Sorumlu:** Matematik Ekibi (Streak & Retention Tasarımı)  
**Tarih:** Hafta 1 (son güncelleme: Hafta 3)  
**Durum:** Kodlandı ve Test Edildi  
**Referans Kod:** `app/core/gamification/streak_engine.py`, `app/core/gamification/constants.py`  
**Birim Testler:** `tests/test_gamification/test_streak_engine.py`  
**Matematiksel ayrıntı:** `docs/03_mathematical_modeling.md` (Bölüm 3.3 ve 4); veritabanı: `docs/04_database_schema_contract.md`  
**Uç durumlar:** `docs/05_edge_case_matrix.md` (yaz saati, saat dilimleri, yıl sonu, artık yıl)  

---

## 1. Günlük Streak (Seri) Kuralları

Kullanıcıların her gün düzenli okuma alışkanlığı kazanması için streak mekaniği şu kurallarla işletilir:

- **Günlük Asgari Eşik:** Bir günün "okundu" (nitelikli) sayılması ve streak'in ilerlemesi için kullanıcının o gün **toplamda en az 10 sayfa** okuma kaydı girmesi şarttır. Eşik, günün **toplam** sayfasına uygulanır (5 + 5 sayfa = 10 sayfa, nitelikli).
- **Eşiğin Altı:** 1–9 sayfa arası okumalar XP kazandırır fakat streak'i uzatmaz. Bu gün streak açısından **kaçırılmış gün** sayılır (Bölüm 3).
- **Aynı Gün Çoklu Okuma:** Kullanıcı aynı gün içinde 5 kez okuma kaydı girse bile streak o gün için yalnızca **1 artar**.
- **İlk Okuma:** Sisteme ilk kez **en az 10 sayfalık** okuma giren kullanıcının streak serisi 1 olarak başlatılır.

---

## 2. Zaman Sınırları ve Gece Kuşu Toleransı (Night-Owl Policy)

Kullanıcıların okuma alışkanlıkları gece saatlerine sarkabildiği için katı 00:00 sınırı yerine esnek bir zaman penceresi tanımlanmıştır:

- **Referans Saat Dilimi:** Kullanıcının kayıtlı saat dilimi (varsayılan: `Europe/Istanbul`, UTC+3). Zaman her zaman **sunucu saatinden** hesaplanır; istemci saati kullanılmaz.
- **Gün Bitiş Toleransı:** Gün resmi olarak 00:00'da bitse de, yerel saatle 00:00 – 02:59 arasında yapılan okumalar **önceki güne ait** kabul edilir. Bu günün adı *etkin tarih* (`effective_date`) olarak anılır.
- **Etkin tarih geriye gitmez:** Kullanıcı saat dilimini değiştirerek aynı günü iki kez kazanamaz.
- **Yaz saati (DST):** Gece kuşu sınırı yerel **duvar saatine** göre uygulanır. Saatlerin geri alındığı gün 02:00–02:59 aralığı iki kez yaşanır; ikisi de önceki güne yazılır. Türkiye'de yaz saati uygulaması yoktur (kalıcı UTC+3).
- *Örnek:* Cuma günü gündüz okumayıp Cumartesi gece 01:30'da 15 sayfa okuyan kullanıcının Cuma streak'i bozulmaz; sistem etkin tarihi otomatik olarak Cuma olarak hesaplar.

---

## 3. Kaçırılan Gün ve Dondurma (Streak Freeze) Mekanizması

Kullanıcının hastalık, sınav veya seyahat gibi zorunlu durumlarda emeğini kaybetmemesi için bir emniyet subabı tasarlanmıştır:

- **Haftalık Freeze Hakkı:** Her kullanıcıya haftalık **1 adet** ücretsiz "Streak Freeze" (Dondurma Jokeri) tanımlanır.
- **Kaçırılan gün (nitelikli olmayan gün):** O günün toplam sayfası 10'un altındaysa (hiç okunmadıysa dahi) ve kullanıcının **aktif serisi varsa**:
  - Eğer `freeze_credits >= 1` ise: **her kaçırılan gün için 1 kredi** düşülür, streak **korunur** (artmaz, azalmaz).
  - Eğer `freeze_credits == 0` ise: Seri bozulur (streak 0'a düşer) ve sonraki **nitelikli** günde **1'den başlar**.
- **Aktif seri yoksa** (streak 0) kaçırılan gün hiçbir şeyi değiştirmez ve freeze harcanmaz.
- **Kredi Yenilenmesi:** Kullanılmayan freeze hakları birikmez (maksimum cepte taşınabilir kredi: 1). Kredi her **takvim haftasının Pazartesi günü** (etkin tarihe göre) 1 olarak yenilenir. Gece kuşu kuralı nedeniyle Pazartesi 00:00–02:59 arası okumalar Pazar sayıldığından, yenilenme fiilen yerel saatle Pazartesi 03:00'te geçerli olur.
- **Çoklu Gün Kaybı:** Haftada 1 kredi olduğundan, **aynı takvim haftası (Pazartesi–Pazar) içinde 2 gün kaçırılırsa ikinci günde seri bozulur.**
  - *Bilinen davranış:* Pazar ve Pazartesi farklı haftalara ait olduğu için, ardışık Pazar–Pazartesi günlerinin ikisi de kurtarılabilir; üçüncü gün (Salı) kaçırılırsa seri bozulur.
- *Örnek:* Seri 5 gün; Salı okundu. Çarşamba kaçırıldı → freeze harcanır, seri 5'te kalır. Perşembe de kaçırıldı → seri bozulur (0). Cuma 12 sayfa okundu → seri 1.

---

## 4. Streak Sadakat Çarpanı (XP Multiplier)

Uzun soluklu serileri ödüllendirmek amacıyla streak uzadıkça okumalardan kazanılan **taban XP**'ye çarpan uygulanır:

| Günlük Streak Serisi | XP Çarpanı | Örnek Getiri (20 Sayfa İçin) |
|---|---|---|
| **1 – 6 Gün** | 1.0x (Normal) | 20 XP |
| **7 – 13 Gün** | 1.10x (%10 Bonus) | 22 XP |
| **14 – 29 Gün** | 1.15x (%15 Bonus) | 23 XP |
| **30+ Gün** | 1.25x (%25 Bonus) | 25 XP |

- **Gün sayımı bugünü içerir:** Önceki günlerde 6 günlük seri varsa, bugün nitelikli olunca 7. gün olur ve %10 bonus bugünkü okumaya da uygulanır.
- **Çarpan yalnızca günlük taban okuma XP'sine** uygulanır; günlük hedef bonusu, kitap bitirme ve quiz XP'si çarpana girmez.
- **Tam sayı kuralı:** Bonus `taban_xp × yüzde ÷ 100` işleminin **aşağı yuvarlanmış** tam sayı değeridir (örn. 35 sayfa, %10 → 3 XP).

---

## 5. PostgreSQL Şeması İçin Alanlar

Kesin şema `docs/04_database_schema_contract.md` içindedir. Streak için temel alanlar (`user_gamification`):
- `current_streak` (integer, default 0)
- `longest_streak` (integer, default 0)
- `freeze_credits` (integer, default 1, 0–1 arası)
- `streak_settled_through` (date): işlenmiş son etkin gün
- `timezone` (varchar, default `Europe/Istanbul`)

Gün bazlı toplamlar `user_daily_progress`, freeze/bozulma geçmişi `streak_events` tablosundadır.

---

## 6. Matematiksel Doğrulama & Edge Case Senaryoları
- **Takvim Geçişleri:** 31 Aralık → 1 Ocak ve artık yıl (28 → 29 Şubat → 1 Mart) geçişlerinde gün farkı aritmetiği kesintisiz işler; artık yılda 29 Şubat'ı atlamak kaçırılmış gün sayılır. (Testlerle doğrulanmıştır.)
- **Gece Yarısı Geçişi:** 23:59 ve 00:01 okumaları aynı etkin güne yazılır; streak yalnızca bir kez artar.
- **En Uzun Seri:** Seri bozulsa bile (bozulduktan sonra yeni seri 1'den başlar) kullanıcının ulaştığı `longest_streak` rekoru kalıcı olarak korunur.
- **Kaçırılan günlerin işlenmesi:** Kullanıcı döndüğünde `settle_until` kaçırılan günleri sırayla işler; sonuç, günleri tek tek işlemekle aynıdır.

---

## 7. Güncelleme Geçmişi

| Hafta | Değişiklik |
|---|---|
| 1 | İlk şartname. |
| 4 | Yaz saati ve uç saat dilimi davranışı yazıldı. Gece kuşu sınırı parametresinin (`cutoff_hour`) 0–23 dışında olması artık hata verir. |
| 3 | Kod yolları `app/core/gamification/` olarak güncellendi. İlk okuma 10 sayfa eşiğine bağlandı. Eşiğin altındaki günün kaçırılmış gün sayıldığı yazıldı. Saat dilimi "sabit İstanbul"dan "kullanıcının kayıtlı saat dilimi"ne çevrildi. Freeze yenilenmesi etkin tarihe bağlandı. "Çoklu gün kaybı" kuralı netleştirildi (kaçırılan her gün 1 kredi, aynı haftada 2 gün kaçırılırsa seri bozulur). Çarpanın yalnızca taban XP'ye uygulandığı ve tam sayı kuralı eklendi. Alan adları sözleşmeyle eşitlendi. |
