import "server-only";
import { toBadge } from "@/lib/data/badges";
import type { CoverPattern, ReadingLogResult, ShelfItem, ShelfStatus } from "@/lib/types";
import { api, type ApiResult } from "./api";
import type { BackendBook } from "./content";
import { toBook } from "./content";

/**
 * Okuma rafları (`/api/v1/users/me/books`) ve okuma kaydı (`/api/v1/reading-logs`).
 */

export const SHELF_STATUSES: readonly ShelfStatus[] = ["want", "reading", "read"];
export { UUID_RE } from "./validate";

type BackendShelfItem = BackendBook & { status: ShelfStatus; updated_at: string };

function toShelfItem(b: BackendShelfItem): ShelfItem {
  const book = toBook(b);
  return {
    bookId: b.id,
    slug: b.slug,
    title: b.title,
    author: book.author,
    pages: b.page_count,
    color: book.color,
    ink: book.ink,
    pattern: book.pattern as CoverPattern,
    status: b.status,
    updatedAt: b.updated_at,
  };
}

const PAGE = 100;

/** Üyenin raflarındaki bütün kitaplar (en son güncellenen üstte). */
export async function getShelves(): Promise<ShelfItem[]> {
  const items: ShelfItem[] = [];
  for (let offset = 0; ; offset += PAGE) {
    const res = await api<{ items: BackendShelfItem[]; total: number }>("/api/v1/users/me/books", {
      query: { limit: PAGE, offset },
    });
    if (!res.ok) throw new Error(`Raflar yüklenemedi: ${res.message}`);
    items.push(...res.data.items.map(toShelfItem));
    if (items.length >= res.data.total || res.data.items.length === 0) return items;
  }
}

export async function setShelf(bookId: string, status: ShelfStatus) {
  return api(`/api/v1/users/me/books/${bookId}`, { method: "PUT", body: { status } });
}

export async function removeFromShelf(bookId: string) {
  return api(`/api/v1/users/me/books/${bookId}`, { method: "DELETE" });
}

/* ------------------------------- Okuma kaydı ------------------------------- */

type BadgeRow = { code: string; title: string; description: string; earned: boolean };

async function earnedBadges(): Promise<Map<string, BadgeRow>> {
  const res = await api<{ badges: BadgeRow[] }>("/api/v1/gamification/me");
  return new Map(res.ok ? res.data.badges.filter((b) => b.earned).map((b) => [b.code, b]) : []);
}

type ReadingLogResponse = {
  earned_xp: number;
  new_streak: number;
  is_streak_extended: boolean;
  leveled_up: boolean;
  current_level: number;
  xp_summary: { base_xp: number; target_bonus_xp: number; streak_multiplier_xp: number; book_completion_xp: number };
  gamification_state: { total_xp: number };
  book: { completed: boolean };
};

/**
 * "Bugün kaç sayfa okudun?" kaydı. `idempotencyKey` formla birlikte üretilir:
 * aynı form iki kez gönderilirse (çift tık, yeniden deneme) backend ilk yanıtı
 * tekrar döner, XP ikinci kez verilmez. Yeni rozetler, kayıttan önceki ve
 * sonraki rozet listesi karşılaştırılarak bulunur.
 */
export async function logReading(bookId: string, pages: number, idempotencyKey: string): Promise<ApiResult<ReadingLogResult>> {
  const before = await earnedBadges();
  const res = await api<ReadingLogResponse>("/api/v1/reading-logs", {
    method: "POST",
    body: { book_id: bookId, pages_read: pages },
    headers: { "Idempotency-Key": idempotencyKey },
  });
  if (!res.ok) return res;
  const after = await earnedBadges();
  const d = res.data;
  return {
    ok: true,
    status: res.status,
    data: {
      earnedXp: d.earned_xp,
      totalXp: d.gamification_state.total_xp,
      level: d.current_level,
      leveledUp: d.leveled_up,
      streak: d.new_streak,
      streakExtended: d.is_streak_extended,
      bookCompleted: d.book.completed,
      breakdown: {
        baseXp: d.xp_summary.base_xp,
        targetBonusXp: d.xp_summary.target_bonus_xp,
        streakBonusXp: d.xp_summary.streak_multiplier_xp,
        bookCompletionXp: d.xp_summary.book_completion_xp,
      },
      newBadges: [...after.values()].filter((b) => !before.has(b.code)).map((b) => toBadge(b)),
    },
  };
}
