export function cn(...parts: Array<string | false | null | undefined>) {
  return parts.filter(Boolean).join(" ");
}

/**
 * Seviye formülü backend'deki oyunlaştırma motoruyla AYNIDIR
 * (`app/core/gamification/level_engine.py`, `config/gamification.yaml` → `level.xp_base`):
 * Eşik(L) = 100 · (L − 1)². Kesin değerler `GET /api/v1/gamification/me`'den gelir;
 * bu fonksiyon yalnızca elde sadece toplam XP olan yerler (menü, arkadaş kartı) içindir.
 */
export const LEVEL_XP_BASE = 100;

const threshold = (level: number) => LEVEL_XP_BASE * (level - 1) ** 2;

export function levelInfo(xp: number) {
  const safe = Math.max(0, Math.floor(xp));
  const level = Math.floor(Math.sqrt(safe / LEVEL_XP_BASE)) + 1;
  const base = threshold(level);
  const needed = threshold(level + 1) - base;
  const into = safe - base;
  return { level, into, needed, pct: into / needed };
}

export function initials(name: string) {
  const parts = name.trim().split(/\s+/);
  const first = parts[0]?.[0] ?? "";
  const last = parts.length > 1 ? (parts[parts.length - 1]?.[0] ?? "") : "";
  return (first + last).toLocaleUpperCase("tr");
}

/** "az önce", "3 saat önce", "2 gün önce" ... */
export function timeAgo(iso: string, now = Date.now()) {
  const then = Date.parse(iso);
  if (Number.isNaN(then)) return "";
  const s = Math.max(0, Math.floor((now - then) / 1000));
  if (s < 60) return "az önce";
  const m = Math.floor(s / 60);
  if (m < 60) return `${m} dakika önce`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} saat önce`;
  const d = Math.floor(h / 24);
  if (d < 7) return `${d} gün önce`;
  const w = Math.floor(d / 7);
  if (w < 5) return `${w} hafta önce`;
  return new Date(then).toLocaleDateString("tr-TR", { day: "numeric", month: "long", year: "numeric" });
}

export function formatDateTime(ms: number) {
  return new Date(ms).toLocaleString("tr-TR", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const TR_MAP: Record<string, string> = { ç: "c", ğ: "g", ı: "i", ö: "o", ş: "s", ü: "u", â: "a", î: "i", û: "u" };

/** Baştaki ve sondaki "-" karakterlerini atar (geri izleme yapan düzenli ifade yerine). */
function trimDashes(text: string) {
  let start = 0;
  let end = text.length;
  while (start < end && text[start] === "-") start++;
  while (end > start && text[end - 1] === "-") end--;
  return text.slice(start, end);
}

/** "Kürk Mantolu Madonna" → "kurk-mantolu-madonna" */
export function slugify(text: string) {
  const slug = text
    .toLocaleLowerCase("tr")
    .replace(/[çğıöşüâîû]/g, (ch) => TR_MAP[ch] ?? ch)
    .normalize("NFKD")
    .replace(/[̀-ͯ]/g, "")
    .replace(/[^a-z0-9]+/g, "-");
  return trimDashes(trimDashes(slug).slice(0, 60));
}
