import "server-only";
import { cookies } from "next/headers";
import { ADMIN_COOKIE, REMEMBER_MAX_AGE_S, SESSION_MAX_AGE_S, USER_COOKIE } from "@/lib/auth-constants";
import { clientIp, userAgent } from "./request";

/**
 * Backend (FastAPI) istemcisi. SADECE sunucuda çalışır.
 *
 * - Verinin tek kaynağı backend'dir; web hiçbir şeyi kendisi saklamaz.
 * - Adres `BACKEND_URL` ortam değişkeninden gelir (bkz. `.env.example`).
 * - Oturum anahtarı httpOnly çerezde durur ve buradan `Authorization: Bearer`
 *   başlığıyla backend'e iletilir. Anahtar tarayıcıdaki JavaScript'e hiç verilmez:
 *   bu modül `server-only`'dir ve dönen veriler anahtarı içermez.
 * - İstemcinin IP'si `X-Forwarded-For` ile iletilir; backend bu başlığa yalnızca
 *   `TRUSTED_PROXIES` listesindeki adreslerden (yani bu web sunucusundan) güvenir.
 *   Böylece giriş/kayıt hız sınırları gerçek ziyaretçiye göre işler.
 */

const BASE = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");
const TIMEOUT_MS = 10_000;
const TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;
const prod = process.env.NODE_ENV === "production";

export type ApiError = {
  status: number;
  code: string;
  message: string;
  /** Alan adı → mesaj (backend'in `error.details` listesinden). */
  fields: Record<string, string>;
  /** `Retry-After` (saniye). */
  retryAfter?: number;
};

export type ApiResult<T> = ({ ok: true; status: number; data: T }) | ({ ok: false } & ApiError);

export type Auth = "member" | "admin" | "none";

type Options = {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  /** Hangi oturum çerezi gönderilsin. Varsayılan: üye (varsa). */
  auth?: Auth;
  query?: Record<string, string | number | boolean | undefined | null>;
  headers?: Record<string, string>;
};

const UNAVAILABLE: ApiError = {
  status: 503,
  code: "backend_unavailable",
  message: "Sunucuya şu anda ulaşılamıyor. Biraz sonra tekrar dene.",
  fields: {},
};

async function tokenFor(auth: Auth): Promise<string | null> {
  if (auth === "none") return null;
  const value = (await cookies()).get(auth === "admin" ? ADMIN_COOKIE : USER_COOKIE)?.value;
  return value && TOKEN_RE.test(value) ? value : null;
}

/** Çerezde (biçim olarak geçerli) bir oturum anahtarı var mı? Backend'e sormaz. */
export async function hasSessionCookie(auth: Exclude<Auth, "none">) {
  return (await tokenFor(auth)) !== null;
}

function toUrl(path: string, query?: Options["query"]) {
  const url = new URL(`${BASE}${path}`);
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") url.searchParams.set(k, String(v));
  }
  return url;
}

function parseError(status: number, body: unknown, retryAfter: string | null): ApiError {
  const err = (body as { error?: { code?: unknown; message?: unknown; details?: unknown } } | null)?.error;
  const fields: Record<string, string> = {};
  if (Array.isArray(err?.details)) {
    for (const d of err.details as { loc?: unknown[]; msg?: unknown }[]) {
      const key = Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1] ?? "") : "";
      if (key && typeof d.msg === "string" && !(key in fields)) fields[key] = d.msg;
    }
  }
  const wait = Number(retryAfter);
  return {
    status,
    code: typeof err?.code === "string" ? err.code : "http_error",
    message: typeof err?.message === "string" ? err.message : "İstek işlenemedi.",
    fields,
    ...(Number.isFinite(wait) && wait > 0 ? { retryAfter: wait } : {}),
  };
}

/** Backend'e istek atar. Ağ hatasında da `ok: false` döner (istisna fırlatmaz). */
export async function api<T>(path: string, opts: Options = {}): Promise<ApiResult<T>> {
  const headers = new Headers({ Accept: "application/json", ...opts.headers });
  const ip = await clientIp();
  if (ip !== "bilinmiyor") headers.set("X-Forwarded-For", ip);
  const ua = await userAgent();
  if (ua) headers.set("User-Agent", ua);
  const token = await tokenFor(opts.auth ?? "member");
  if (token) headers.set("Authorization", `Bearer ${token}`);
  let body: string | undefined;
  if (opts.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(opts.body);
  }

  let res: Response;
  try {
    res = await fetch(toUrl(path, opts.query), {
      method: opts.method ?? "GET",
      headers,
      body,
      cache: "no-store",
      redirect: "error",
      signal: AbortSignal.timeout(TIMEOUT_MS),
    });
  } catch {
    return { ok: false, ...UNAVAILABLE };
  }

  const text = res.status === 204 ? "" : await res.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = undefined;
    }
  }
  if (!res.ok) return { ok: false, ...parseError(res.status, data, res.headers.get("retry-after")) };
  return { ok: true, status: res.status, data: data as T };
}

/** Sonuç başarısızsa hata fırlatır (sayfalar için: hata sınırı `error.tsx` yakalar). */
export function unwrap<T>(result: ApiResult<T>): T {
  if (!result.ok) throw new Error(`Backend hatası (${result.status} ${result.code}): ${result.message}`);
  return result.data;
}

/* --------------------------------- Çerezler --------------------------------- */

export type BackendSession = { token: string; kind: "member" | "admin"; expires_at: string; persistent: boolean };

/** Backend'in verdiği oturum anahtarını httpOnly çereze yazar. */
export async function storeSession(session: BackendSession) {
  const jar = await cookies();
  if (session.kind === "admin") {
    jar.set(ADMIN_COOKIE, session.token, {
      httpOnly: true,
      secure: prod,
      sameSite: "strict",
      path: "/",
      maxAge: SESSION_MAX_AGE_S,
      priority: "high",
    });
    return;
  }
  jar.set(USER_COOKIE, session.token, {
    httpOnly: true,
    secure: prod,
    sameSite: "lax",
    path: "/",
    // "Beni hatırla" yoksa çerez tarayıcı kapanınca silinir.
    ...(session.persistent ? { maxAge: REMEMBER_MAX_AGE_S } : {}),
  });
}

export async function clearSession(kind: "member" | "admin") {
  (await cookies()).delete(kind === "admin" ? ADMIN_COOKIE : USER_COOKIE);
}
