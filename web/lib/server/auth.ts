import "server-only";
import { redirect } from "next/navigation";
import { cache } from "react";
import { ADMIN_LOGIN_PATH } from "@/lib/auth-constants";
import { api, clearSession, hasSessionCookie, storeSession, type ApiError, type BackendSession } from "./api";
import type { BackendUser } from "./users";

/**
 * Yönetici kimlik doğrulaması: backend'in `/api/v1/admin` uçları.
 *
 * - Yönetici, `users.role = admin` olan bir üyedir. Rol, sunucuda
 *   `python -m app.scripts.users set-role <kullanıcı> admin` ile verilir.
 *   Ayrı bir yönetici şifresi (ortam değişkeni) artık yoktur.
 * - Yönetici oturumu üye oturumundan ayrıdır: 8 saat, 45 dakika hareketsizlikte
 *   kapanır (backend uygular). Anahtar httpOnly, SameSite=Strict çerezde durur.
 * - Her yönetim sayfası ve her yönetim eylemi `requireAdmin()` çağırır;
 *   middleware'deki çerez kontrolü sadece yönlendirme kolaylığıdır.
 */

export type AdminSession = {
  username: string;
  displayName: string;
};

export type AdminSessionInfo = {
  id: string;
  current: boolean;
  createdAt: number;
  lastSeenAt: number;
  expiresAt: number;
  userAgent: string;
  ip: string;
};

export function adminConfigured() {
  return true;
}

/** Yönetici girişi. Başarılıysa anahtar çereze yazılır. */
export async function createSession(
  identifier: string,
  password: string,
): Promise<{ ok: true } | ({ ok: false } & ApiError)> {
  const res = await api<{ user: BackendUser; session: BackendSession }>("/api/v1/admin/login", {
    method: "POST",
    auth: "none",
    body: { identifier, password },
  });
  if (!res.ok) return res;
  await storeSession(res.data.session);
  return { ok: true };
}

export const getAdminSession = cache(async (): Promise<AdminSession | null> => {
  if (!(await hasSessionCookie("admin"))) return null;
  const res = await api<BackendUser>("/api/v1/admin/me", { auth: "admin" });
  return res.ok ? { username: res.data.username, displayName: res.data.display_name } : null;
});

/** Oturum yoksa giriş sayfasına yönlendirir. Her yönetim sayfası ve eylemi bunu çağırır. */
export async function requireAdmin(): Promise<AdminSession> {
  const session = await getAdminSession();
  if (!session) redirect(ADMIN_LOGIN_PATH);
  return session;
}

export async function destroyCurrentSession() {
  await api("/api/v1/admin/logout", { method: "POST", auth: "admin" });
  await clearSession("admin");
}

export async function destroyOtherSessions(): Promise<number> {
  const res = await api<{ revoked: number }>("/api/v1/admin/sessions", { method: "DELETE", auth: "admin" });
  return res.ok ? res.data.revoked : 0;
}

type BackendSessionInfo = {
  id: string;
  current: boolean;
  created_at: string;
  last_seen_at: string;
  expires_at: string;
  user_agent: string | null;
  ip: string | null;
};

export async function listSessions(): Promise<AdminSessionInfo[]> {
  const res = await api<{ sessions: BackendSessionInfo[] }>("/api/v1/admin/sessions", { auth: "admin" });
  if (!res.ok) return [];
  return res.data.sessions
    .map((s) => ({
      id: s.id,
      current: s.current,
      createdAt: Date.parse(s.created_at),
      lastSeenAt: Date.parse(s.last_seen_at),
      expiresAt: Date.parse(s.expires_at),
      userAgent: s.user_agent ?? "",
      ip: s.ip ?? "",
    }))
    .sort((a, b) => b.lastSeenAt - a.lastSeenAt);
}
