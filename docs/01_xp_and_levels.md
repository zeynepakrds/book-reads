# BookReads Gamification Şartnamesi — Bölüm 1: XP, Seviyeler ve Anti-Spam

**Sorumlu:** Matematik Ekibi (XP & Level Tasarımı)    
**Tarih:** Hafta 1 (son güncelleme: Hafta 3)  
**Durum:** Kodlandı ve Test Edildi  
**Referans Kod:** `app/core/gamification/xp_engine.py`, `app/core/gamification/level_engine.py`, `app/core/gamification/constants.py`  
**Birim Testler:** `tests/test_gamification/test_xp_engine.py`, `tests/test_gamification/test_level_engine.py`  
**Matematiksel ayrıntı:** `docs/03_mathematical_modeling.md`  
**Uç durumlar:** `docs/05_edge_case_matrix.md`  

---

## 1. Temel XP Kazanım Kuralları

Kullanıcıların okuma motivasyonunu sürekli canlı tutmak amacıyla deneyim puanı (XP) dağıtım kuralları şu şekilde belirlenmiştir:

| Eylem | Kazanılan XP | Açıklama |
|---|---|---|
| **Sayfa Okuma (Temel)** | +1 XP / sayfa | Okunan her sayfa için temel kazanım (günlük 100 sayfaya kadar; sonrası için Bölüm 2). |
| **Günlük Hedef Tamamlama** | +15 XP (Bonus) | Kullanıcının belirlediği günlük hedef (örn. 25 sayfa) tamamlandığında günde 1 kez verilir. |
| **Kitap Bitirme Bonusu** | Toplam Sayfa × 0.20 (**kitap başına en fazla 200 XP**) | Kitap tamamlandığında sayfa sayısının %20'si kadar ekstra toplu bonus verilir (Örn: 350 sayfalık kitap = +70 XP; 1.000 sayfa ve üzeri kitaplar = +200 XP). Her kitap için kullanıcı başına yalnızca 1 kez. |
| **Kitap Quiz Başarısı** | +5 XP / doğru cevap | Kitapla ilgili quizlerde doğru bilinen her soru için; quiz başına yalnızca ilk deneme sayılır. |

Streak (seri) çarpanları ayrı şartnamede tanımlıdır (`docs/02_streaks_and_freezes.md`); çarpan yalnızca günlük **taban** okuma XP'sine uygulanır.

---

## 2. Suistimal ve Bot Koruması (Diminishing Returns / Soft Cap)

Kullanıcıların haksız seviye atlamasını ve bir günde binlerce sayfa girmesini engellemek için **kademeli azalan getiri** kuralı uygulanır:

- **0 – 100 Sayfa / gün:** %100 XP (1 sayfa = 1.0 XP)
- **101 – 250 Sayfa / gün:** %50 XP (1 sayfa = 0.5 XP)
- **251+ Sayfa / gün:** %10 XP (1 sayfa = 0.1 XP)
- **Günlük Maksimum Temel XP Tavanı:** 200 XP (bonuslar hariç bir gün içinde sadece okuma yaparak kazanılabilecek tavan puan; 500 sayfada ulaşılır).

Kademeler, günün **toplam** sayfası üzerinden hesaplanır. Sayfaların gün içinde kaç oturuma bölündüğü sonucu değiştirmez.

*Örnek:* Bir günde 300 sayfa okuma giren bir kullanıcı, 300 XP yerine:  
`(100 × 1.0) + (150 × 0.5) + (50 × 0.1) = 100 + 75 + 5 = 180 XP` kazanır.

---

## 3. Seviye Atlama (Level Progression) Eğrisi

Kullanıcıların ilk seviyeleri hızlı geçip oyuna ısınmasını, ileri seviyelerde ise rekabetin dengeli kalmasını sağlayan **polinomiyal karekök modeli** benimsenmiştir:

### 3.1. Seviye Hesaplama Formülü:
$$\text{Level}(XP) = \left\lfloor 0.1 \times \sqrt{\text{Toplam XP}} \right\rfloor + 1$$

Uygulamada kayan nokta hatası olmaması için aynı sonucu veren tam sayı biçimi kullanılır: `isqrt(XP) // 10 + 1`.

Tersinden, bir seviyeye ulaşmak için gereken toplam XP eşiği:
$$\text{Gereken XP}(L) = \left( \frac{L - 1}{0.1} \right)^2 = 100 \times (L - 1)^2$$

### 3.2. Seviye Eşikleri ve İlerleme Tablosu:

| Seviye (Level) | Gereken Toplam XP | Seviye Unvanı | Yaklaşık Okuma Karşılığı (yalnızca sayfa ve kitap bonusu) |
|---|---|---|---|
| **Level 1** | 0 XP | Yeni Başlayan | 0 sayfa |
| **Level 2** | 100 XP | Meraklı Okur | ~100 sayfa (veya 1 kısa kitap) |
| **Level 3** | 400 XP | Kitap Dostu | ~350 sayfa + bonuslar |
| **Level 4** | 900 XP | Kitap Kurdu | ~2-3 kitap |
| **Level 5** | 1.600 XP | Edebiyat Gezgini | ~5 kitap |
| **Level 6** | 2.500 XP | Satır Avcısı | ~8 kitap |
| **Level 7** | 3.600 XP | Sayfa Ustası | ~12 kitap |
| **Level 8** | 4.900 XP | Kütüphane Sakini | ~16 kitap |
| **Level 9** | 6.400 XP | Hikaye Muhafızı | ~20 kitap |
| **Level 10** | 8.100 XP | Bilge / Filozof | ~25+ kitap |

Not: "Okuma karşılığı" sütunu, yalnızca sayfa XP'si ve kitap bitirme bonusu varsayılarak (yaklaşık 280 sayfalık kitaplarla) yapılmış kaba bir tahmindir. Günlük hedef, streak ve quiz bonusları dahil edildiğinde gerçek kullanıcılar bu seviyelere daha kısa sürede ulaşır; simülasyon sonuçları için bkz. `docs/03_mathematical_modeling.md` Bölüm 5.

Seviye sistemi **açık uçludur** (yapay bir üst sınır yoktur). Bu tablo yalnızca Level 1–10 için unvan tanımlar; Level 11 ve üstü için unvan henüz belirlenmemiştir.

---

## 4. Matematiksel Doğrulama & Edge Case Senaryoları
- **Negatif Sayfa Girişi:** Sistem `sayfa_sayisi < 0` durumunda `ValueError` fırlatır, geçersiz veri tabana işlenmez.
- **Sıfır Sayfa Girişi:** 0 XP ve `is_target_completed: False` döner.
- **Yuvarlama:** Tüm XP değerleri **tam sayıdır ve aşağı yuvarlanır** (örn. 101 sayfa = 100,5 XP → 100 XP). Seviye içi ilerleme yüzdesi 2 ondalık basamağa **aşağı** yuvarlanır (örn. 1.450 XP → %78,57); böylece %100 yalnızca seviye atlandığında (yeni seviyenin %0'ı olarak) görünür.
- **Çoklu Giriş:** Gün içinde parça parça sayfa ekleme durumunda `already_read_today` parametresiyle önceki kademe korunur; günlük toplam XP, oturum sayısından bağımsızdır.
- **Günlük Üst Sınır:** Okuma kaynaklı XP (taban 200 + hedef 15 + streak bonusu en fazla 50) bir günde en fazla 265'tir.

---

## 5. Güncelleme Geçmişi

| Hafta | Değişiklik |
|---|---|
| 1 | İlk şartname. |
| 4 | İlerleme yüzdesi "2 ondalığa yuvarlanır" yerine "2 ondalığa aşağı yuvarlanır" olarak düzeltildi (uç durum matrisinde bulunan hata: Level 101+ için %100,00 görünebiliyordu). |
| 3 | Kod yolları `app/core/gamification/` olarak güncellendi. Kitap bitirme bonusuna kitap başına 200 XP tavanı yazıldı (kodda Hafta 2'den beri uygulanıyordu). Yuvarlama kuralı kodla eşitlendi (XP aşağı yuvarlanır, yüzde 2 ondalık). Seviye tablosundaki okuma karşılığı sütunu netleştirildi. |
