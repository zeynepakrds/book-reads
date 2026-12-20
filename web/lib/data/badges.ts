import type { Badge, BadgeIconName } from "@/lib/types";

/**
 * Rozet kataloğu backend'in oyunlaştırma motorundan gelir
 * (`app/core/gamification/badge_evaluator.py`, eşikler `config/gamification.yaml`).
 * Burada sadece görünüm durur: her rozet kodunun simgesi ve rengi.
 * Ad ve açıklama da backend'den gelir; aşağıdaki metinler yalnızca giriş
 * yapmamış ziyaretçiye (ana sayfa) gösterilen örnek liste içindir.
 */
export const badgeLooks: Record<string, { icon: BadgeIconName; tone: string }> = {
  first_step: { icon: "BookOpen", tone: "#5b4cf0" },
  book_collector: { icon: "Library", tone: "#9b5cf6" },
  on_fire: { icon: "Flame", tone: "#e87a24" },
  streak_master: { icon: "Zap", tone: "#d99a0b" },
  bookworm: { icon: "Target", tone: "#13a08f" },
  marathon_reader: { icon: "Compass", tone: "#2f9fe0" },
  rising_star: { icon: "Trophy", tone: "#d99a0b" },
  literary_sage: { icon: "MessageCircle", tone: "#f0476f" },
};

const FALLBACK = { icon: "BookOpen" as BadgeIconName, tone: "#5b4cf0" };

/** Backend'in rozet kaydını ekrandaki `Badge` biçimine çevirir. */
export function toBadge(b: { code: string; title: string; description: string; earned: boolean }): Badge {
  const look = badgeLooks[b.code] ?? FALLBACK;
  return { id: b.code, name: b.title, hint: b.description, earned: b.earned, ...look };
}

/** Ziyaretçiye gösterilen örnek rozetler (kazanılmamış görünür). */
export const badges: Badge[] = [
  { code: "first_step", title: "İlk Adım", description: "İlk kitabını tamamla." },
  { code: "on_fire", title: "Alev Aldı", description: "7 günlük kesintisiz okuma serisine ulaş." },
  { code: "bookworm", title: "Kitap Kurdu", description: "Toplam 1.000 sayfa oku." },
  { code: "book_collector", title: "Kitap Koleksiyoncusu", description: "Toplam 5 kitap tamamla." },
  { code: "rising_star", title: "Yükselen Yıldız", description: "Seviye 5'e ulaş." },
  { code: "streak_master", title: "Seri Ustası", description: "30 günlük kesintisiz okuma serisine ulaş." },
  { code: "marathon_reader", title: "Maraton Okuru", description: "Toplam 5.000 sayfa oku." },
  { code: "literary_sage", title: "Bilge Okur", description: "Seviye 10'a ulaş." },
].map((b) => toBadge({ ...b, earned: false }));
