import "server-only";
import type {
  AvatarIcon,
  ClientFriend,
  ClientFriendRequest,
  FriendActivity,
  FriendFeedItem,
  UserSearchHit,
} from "@/lib/types";
import { api } from "./api";

/**
 * Arkadaşlık sistemi: backend'in `/api/v1/friends` uçları (docs/13).
 *
 * Kurallar backend'dedir: çift başına tek kayıt, karşılıklı istek otomatik kabul,
 * kabul/ret yalnızca alan tarafta, geri çekme yalnızca gönderende, engellenenle
 * etkileşim yok. Hiçbir yanıt e-posta, iç kimlik ya da şifre özeti içermez.
 * Arkadaşların XP/seri bilgisi ve son hareketleri `/api/v1/friends/activity`'den gelir.
 */

export const FRIENDSHIP_ID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export type FriendOutcome = { ok: true; message: string } | { ok: false; error: string };

type Profile = { username: string; display_name: string; avatar_color: string; avatar_icon: AvatarIcon };
type BackendRequest = Profile & { friendship_id: string; created_at: string };
type Overview = {
  friends: (Profile & { friendship_id: string; since: string })[];
  incoming: BackendRequest[];
  outgoing: BackendRequest[];
};
type BackendActivity = {
  book_slug: string;
  book_title: string;
  correct_count: number;
  total: number;
  xp_gained: number;
  at: string;
};
type ActivityResponse = {
  friends: (Profile & {
    friendship_id: string;
    total_xp: number;
    weekly_xp: number;
    streak: number;
    quizzes_completed: number;
    badge_count: number;
    last: BackendActivity | null;
  })[];
  feed: (Profile & BackendActivity)[];
};

const publicProfile = (p: Profile) => ({
  username: p.username,
  displayName: p.display_name,
  color: p.avatar_color,
  icon: p.avatar_icon,
});

const toActivity = (a: BackendActivity): FriendActivity => ({
  bookSlug: a.book_slug,
  bookTitle: a.book_title,
  correctCount: a.correct_count,
  total: a.total,
  xpGained: a.xp_gained,
  at: a.at,
});

const toRequest = (r: BackendRequest): ClientFriendRequest => ({
  friendshipId: r.friendship_id,
  ...publicProfile(r),
  createdAt: r.created_at,
});

/* --------------------------------- Yazma --------------------------------- */

export async function sendRequest(targetUsername: string): Promise<FriendOutcome> {
  const res = await api<Overview>("/api/v1/friends/requests", { method: "POST", body: { username: targetUsername } });
  if (!res.ok) return { ok: false, error: res.message };
  // Karşı taraf bana zaten istek göndermişse backend doğrudan kabul eder.
  const friend = res.data.friends.find((f) => f.username === targetUsername);
  if (friend) return { ok: true, message: `${friend.display_name} ile arkadaş oldunuz!` };
  const sent = res.data.outgoing.find((r) => r.username === targetUsername);
  return { ok: true, message: `${sent?.display_name ?? targetUsername} adlı okura istek gönderildi.` };
}

export async function respondRequest(friendshipId: string, accept: boolean): Promise<FriendOutcome> {
  const res = await api(`/api/v1/friends/requests/${friendshipId}/${accept ? "accept" : "decline"}`, { method: "POST" });
  if (!res.ok) return { ok: false, error: res.message };
  return { ok: true, message: accept ? "Arkadaş oldunuz!" : "İstek reddedildi." };
}

export async function cancelRequest(friendshipId: string): Promise<FriendOutcome> {
  const res = await api(`/api/v1/friends/requests/${friendshipId}`, { method: "DELETE" });
  return res.ok ? { ok: true, message: "İstek geri çekildi." } : { ok: false, error: res.message };
}

export async function removeFriend(friendshipId: string): Promise<FriendOutcome> {
  const res = await api(`/api/v1/friends/${friendshipId}`, { method: "DELETE" });
  return res.ok ? { ok: true, message: "Arkadaşlıktan çıkarıldı." } : { ok: false, error: res.message };
}

/* --------------------------------- Okuma --------------------------------- */

export type FriendsOverview = {
  friends: ClientFriend[];
  incoming: ClientFriendRequest[];
  outgoing: ClientFriendRequest[];
  feed: FriendFeedItem[];
};

export async function getOverview(): Promise<FriendsOverview> {
  const [overview, activity] = await Promise.all([
    api<Overview>("/api/v1/friends"),
    api<ActivityResponse>("/api/v1/friends/activity"),
  ]);
  if (!overview.ok) throw new Error(`Arkadaşlar yüklenemedi: ${overview.message}`);
  const stats = new Map(activity.ok ? activity.data.friends.map((f) => [f.friendship_id, f]) : []);

  const friends: ClientFriend[] = overview.data.friends.map((f) => {
    const s = stats.get(f.friendship_id);
    return {
      friendshipId: f.friendship_id,
      ...publicProfile(f),
      xp: s?.total_xp ?? 0,
      weeklyXp: s?.weekly_xp ?? 0,
      streak: s?.streak ?? 0,
      quizzesCompleted: s?.quizzes_completed ?? 0,
      badgeCount: s?.badge_count ?? 0,
      last: s?.last ? toActivity(s.last) : null,
    };
  });
  // En yeni hareketi olan arkadaş en üstte; hareketsizler XP'ye göre.
  friends.sort((a, b) => (b.last ? Date.parse(b.last.at) : 0) - (a.last ? Date.parse(a.last.at) : 0) || b.xp - a.xp);

  const byNewest = (a: ClientFriendRequest, b: ClientFriendRequest) => Date.parse(b.createdAt) - Date.parse(a.createdAt);
  return {
    friends,
    incoming: overview.data.incoming.map(toRequest).sort(byNewest),
    outgoing: overview.data.outgoing.map(toRequest).sort(byNewest),
    feed: activity.ok ? activity.data.feed.map((a) => ({ ...toActivity(a), ...publicProfile(a) })) : [],
  };
}

/** Kullanıcı adının başına göre arama (en az 2 karakter). E-posta asla dönmez. */
export async function searchUsers(query: string): Promise<UserSearchHit[]> {
  const q = query.trim().toLowerCase();
  if (q.length < 2 || q.length > 20) return [];
  const res = await api<{ results: (Profile & { relation: UserSearchHit["relation"] | "blocked" })[] }>(
    "/api/v1/friends/search",
    { query: { q } },
  );
  if (!res.ok) return [];
  return res.data.results
    .filter((r) => r.relation !== "blocked")
    .map((r) => ({ ...publicProfile(r), relation: r.relation as UserSearchHit["relation"] }));
}
