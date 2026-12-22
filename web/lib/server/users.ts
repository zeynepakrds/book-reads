import "server-only";
import { redirect } from "next/navigation";
import { cache } from "react";
import { toBadge } from "@/lib/data/badges";
import type { AvatarIcon, ClientAccount, GamificationState, Player } from "@/lib/types";
import { api, clearSession, storeSession, type ApiError, type BackendSession } from "./api";

/**
 * Üye hesapları ve oturumları: hepsi backend'in `/api/v1/auth` uçlarında.
 *
 * Yönetici sisteminden ayrıdır: farklı çerez, farklı oturum türü. Bir üye
 * oturumu yönetim paneline, yönetici oturumu da üye sayfalarına yetki vermez
 * (backend de aynı kuralı uygular).
 */

export { USER_COOKIE } from "@/lib/auth-constants";

// Kayıt formunun ön doğrulaması (asıl kontrol backend'de, aynı kurallarla).
export const USERNAME_RE = /^[a-z0-9](?:[a-z0-9_.]{1,18}[a-z0-9])$/;
export const EMAIL_RE = /^[^\s@<>()[\]\\,;:"]{1,64}@[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.[a-z]{2,24}$/;

const RESERVED = new Set([
  "admin", "administrator", "yonetici", "yonetim", "root", "sistem", "system", "destek", "support",
  "ayrac", "moderator", "mod", "misafir", "guest", "null", "undefined", "giris", "uye-ol", "api",
]);

export function isReservedUsername(name: string) {
  return RESERVED.has(name);
}

/* ------------------------------ Backend biçimleri ------------------------------ */

export type BackendUser = {
  id: string;
  username: string;
  email: string;
  display_name: string;
  avatar_color: string;
  avatar_icon: AvatarIcon;
  role: "member" | "admin";
  created_at: string;
  last_login_at: string | null;
};

type BackendBadge = {
  code: string;
  title: string;
  description: string;
  earned: boolean;
  current_value: number;
  target_value: number;
  progress_pct: number;
};

type BackendGamification = {
  total_xp: number;
  weekly_xp: number;
  level: { current: number; current_level_xp: number; next_level_xp: number; xp_to_next_level: number; progress_pct: number };
  streak: { current: number; longest: number; today_counted: boolean; freeze_credits: number; min_pages: number };
  today: { effective_date: string; pages_read: number; daily_target_pages: number };
  stats: { books_completed: number; total_pages_read: number; quizzes_completed: number };
  badges: BackendBadge[];
};

/** Oturumdaki üye (sunucu tarafı). Şifre özeti ya da oturum anahtarı içermez. */
export type CurrentUser = {
  id: string;
  username: string;
  email: string;
  displayName: string;
  color: string;
  icon: AvatarIcon;
  createdAt: number;
};

function toCurrentUser(u: BackendUser): CurrentUser {
  return {
    id: u.id,
    username: u.username,
    email: u.email,
    displayName: u.display_name,
    color: u.avatar_color,
    icon: u.avatar_icon,
    createdAt: Date.parse(u.created_at),
  };
}

export function toGamification(g: BackendGamification): GamificationState {
  return {
    totalXp: g.total_xp,
    weeklyXp: g.weekly_xp,
    level: {
      current: g.level.current,
      currentLevelXp: g.level.current_level_xp,
      nextLevelXp: g.level.next_level_xp,
      xpToNextLevel: g.level.xp_to_next_level,
      progressPct: g.level.progress_pct,
    },
    streak: {
      current: g.streak.current,
      longest: g.streak.longest,
      todayCounted: g.streak.today_counted,
      freezeCredits: g.streak.freeze_credits,
      minPages: g.streak.min_pages,
    },
    today: {
      effectiveDate: g.today.effective_date,
      pagesRead: g.today.pages_read,
      dailyTargetPages: g.today.daily_target_pages,
    },
    stats: {
      booksCompleted: g.stats.books_completed,
      totalPagesRead: g.stats.total_pages_read,
      quizzesCompleted: g.stats.quizzes_completed,
    },
    badges: g.badges.map((b) => ({
      ...toBadge(b),
      currentValue: b.current_value,
      targetValue: b.target_value,
      progressPct: b.progress_pct,
    })),
  };
}

/* --------------------------------- Oturum --------------------------------- */

type AuthResponse = { user: BackendUser; session: BackendSession };

export type AuthOutcome = { ok: true; user: CurrentUser } | ({ ok: false } & ApiError);

/** Giriş: kullanıcı adı ya da e-posta + şifre. Başarılıysa anahtar httpOnly çereze yazılır. */
export async function verifyUserLogin(identifier: string, password: string, remember: boolean): Promise<AuthOutcome> {
  const res = await api<AuthResponse>("/api/v1/auth/login", {
    method: "POST",
    auth: "none",
    body: { identifier, password, remember },
  });
  if (!res.ok) return res;
  await storeSession(res.data.session);
  return { ok: true, user: toCurrentUser(res.data.user) };
}

export async function createUser(input: { username: string; email: string; password: string }): Promise<AuthOutcome> {
  const res = await api<AuthResponse>("/api/v1/auth/register", {
    method: "POST",
    auth: "none",
    body: { ...input, accept_terms: true },
  });
  if (!res.ok) return res;
  await storeSession(res.data.session);
  return { ok: true, user: toCurrentUser(res.data.user) };
}

export async function destroyCurrentUserSession() {
  await api("/api/v1/auth/logout", { method: "POST" });
  await clearSession("member");
}

/** O anki isteğin üyesi (yoksa null). Aynı istekte tekrar çağrılırsa önbellekten gelir. */
export const getCurrentUser = cache(async (): Promise<CurrentUser | null> => {
  const res = await api<BackendUser>("/api/v1/auth/me");
  return res.ok ? toCurrentUser(res.data) : null;
});

/** Oturumdaki üyenin oyun durumu (XP, seviye, seri, rozetler). */
export const getGamification = cache(async (): Promise<GamificationState | null> => {
  const res = await api<BackendGamification>("/api/v1/gamification/me");
  return res.ok ? toGamification(res.data) : null;
});

/** Tarayıcıya gidecek hesap bilgisi (kök layout). */
export async function getCurrentAccount(): Promise<ClientAccount | null> {
  const [u, g] = await Promise.all([getCurrentUser(), getGamification()]);
  if (!u) return null;
  return {
    username: u.username,
    email: u.email,
    displayName: u.displayName,
    color: u.color,
    icon: u.icon,
    xp: g?.totalXp ?? 0,
    weeklyXp: g?.weeklyXp ?? 0,
    streak: g?.streak.current ?? 0,
    badges: g ? g.badges.filter((b) => b.earned).map((b) => b.id) : [],
    quizzesCompleted: g?.stats.quizzesCompleted ?? 0,
    createdAt: u.createdAt,
  };
}

/** Üye değilse giriş sayfasına yönlendirir; girişten sonra `next` adresine dönülür. */
export async function requireUser(next: string): Promise<CurrentUser> {
  const user = await getCurrentUser();
  if (!user) redirect(`/giris?sonra=${encodeURIComponent(next)}`);
  return user;
}

/** Görünen ad, avatar rengi ve simgesi. */
export async function updateMyProfile(patch: { displayName?: string; color?: string; icon?: string }) {
  return api<BackendUser>("/api/v1/users/me", {
    method: "PATCH",
    body: {
      ...(patch.displayName !== undefined && { display_name: patch.displayName }),
      ...(patch.color !== undefined && { avatar_color: patch.color }),
      ...(patch.icon !== undefined && { avatar_icon: patch.icon }),
    },
  });
}

/* -------------------------------- Sıralama -------------------------------- */

type LeaderboardItem = {
  user_id: string;
  username: string;
  display_name: string;
  avatar_color: string;
  avatar_icon: AvatarIcon;
  total_xp: number;
  weekly_xp: number;
  current_streak: number;
};
type LeaderboardPage = { items: LeaderboardItem[]; total: number };

const LEADERBOARD_SIZE = 50;

/** İki dönemin listesi; her biri backend'in K4 sırasıyla gelir. */
export type Leaderboard = { week: Player[]; all: Player[] };

const toPlayer = (p: LeaderboardItem): Player => ({
  id: `u:${p.username}`,
  name: p.display_name,
  xp: p.total_xp,
  weeklyXp: p.weekly_xp,
  streak: p.current_streak,
  color: p.avatar_color,
  icon: p.avatar_icon,
});

/**
 * Herkes sıralamasında ilk 50 alınır; arkadaş sıralamasında tüm sayfalar
 * çekilir (arkadaş sayısı 200'e kadar çıkabilir). İstek başarısızsa liste boş döner.
 */
async function getPeriod(period: "weekly" | "all", scope: "all" | "friends"): Promise<Player[]> {
  const players: Player[] = [];
  for (let page = 1; ; page++) {
    const res = await api<LeaderboardPage>("/api/v1/leaderboard", {
      query: { period, scope, page, size: LEADERBOARD_SIZE },
    });
    if (!res.ok) return [];
    players.push(...res.data.items.map(toPlayer));
    if (scope === "all" || res.data.items.length === 0 || players.length >= res.data.total) return players;
  }
}

/**
 * Sıra backend'de belirlenir; web listeyi yeniden sıralamaz. Üye oturumu varsa
 * backend, üyeyle arasında engel olan okurları listeden çıkarır.
 * `scope: "friends"` üye oturumu ister: üyenin kendisi ve arkadaşları.
 */
export async function getLeaderboard(scope: "all" | "friends" = "all"): Promise<Leaderboard> {
  const [week, all] = await Promise.all([getPeriod("weekly", scope), getPeriod("all", scope)]);
  return { week, all };
}
