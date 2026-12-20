"use server";

import { revalidatePath } from "next/cache";
import { cleanName, isAvatarColor, isAvatarIcon } from "@/lib/settings";
import { createComment } from "@/lib/server/content";
import { answerAttempt, openNextQuestion, startAttempt, type AnswerOutcome } from "@/lib/server/quiz";
import { consume } from "@/lib/server/rate-limit";
import { logReading, removeFromShelf, setShelf, SHELF_STATUSES } from "@/lib/server/reading";
import { getCurrentUser, updateMyProfile } from "@/lib/server/users";
import { cleanText, SLUG_RE, UUID_RE } from "@/lib/server/validate";
import type { Comment, PublicQuestion, ReadingLogResult, ShelfStatus } from "@/lib/types";

/**
 * Herkese açık sunucu eylemleri. Bu dosyadaki her fonksiyon internetten
 * çağrılabilir bir uç noktadır; bu yüzden:
 * - quiz, yorum, raf ve okuma eylemleri ÜYE oturumu ister,
 * - her girdi burada da doğrulanır (asıl kural backend'de),
 * - istek sayısı sınırlanır (backend de ayrıca sınırlar).
 * Veri backend'e (FastAPI) yazılır; web hiçbir şey saklamaz.
 */

const LOGIN_NEEDED = { ok: false as const, error: "Bunun için giriş yapmalısın.", needLogin: true as const };

/* --------------------------------- Quiz --------------------------------- */

export type StartQuizResult =
  | { ok: true; attemptId: string; questions: PublicQuestion[] }
  | { ok: false; error: string; needLogin?: true };

export async function startQuiz(bookSlug: string, mode: "tek" | "duello"): Promise<StartQuizResult> {
  const user = await getCurrentUser();
  if (!user) return LOGIN_NEEDED;
  if (typeof bookSlug !== "string" || !SLUG_RE.test(bookSlug) || (mode !== "tek" && mode !== "duello")) {
    return { ok: false, error: "Geçersiz istek." };
  }
  if (consume(`tur:${user.id}`, 40, 10 * 60_000).limited) {
    return { ok: false, error: "Çok fazla tur başlattın. Biraz mola ver :)" };
  }
  return startAttempt(bookSlug, mode);
}

/**
 * Cevap kontrolü ve puan SUNUCUDA (backend). Tarayıcı sadece “şu soruya şu
 * şıkkı seçtim” der; süre backend saatiyle ölçülür, puanı backend hesaplar.
 * choice = -1 → süre doldu.
 */
export async function answerQuestion(
  attemptId: string,
  questionId: string,
  choice: number,
): Promise<AnswerOutcome | typeof LOGIN_NEEDED> {
  const user = await getCurrentUser();
  if (!user) return LOGIN_NEEDED;
  if (
    typeof attemptId !== "string" || !UUID_RE.test(attemptId) ||
    typeof questionId !== "string" || !UUID_RE.test(questionId) ||
    !Number.isInteger(choice) || choice < -1 || choice > 3
  ) {
    return { ok: false, error: "Geçersiz istek." };
  }
  if (consume(`cevap:${user.id}`, 120, 60_000).limited) {
    return { ok: false, error: "Çok hızlı istek gönderildi." };
  }
  return answerAttempt(attemptId, questionId, choice);
}

export async function nextQuestion(attemptId: string): Promise<{ ok: boolean }> {
  const user = await getCurrentUser();
  if (!user || typeof attemptId !== "string" || !UUID_RE.test(attemptId)) return { ok: false };
  return { ok: await openNextQuestion(attemptId) };
}

/* -------------------------------- Yorumlar -------------------------------- */

export type PostCommentResult = { ok: true; comment: Comment } | { ok: false; error: string; needLogin?: true };

/** Yazarın adı, rengi ve simgesi tarayıcıdan DEĞİL, backend'deki hesaptan alınır. */
export async function postComment(input: { bookSlug: string; text: string }): Promise<PostCommentResult> {
  const user = await getCurrentUser();
  if (!user) return LOGIN_NEEDED;
  if (!input || typeof input !== "object") return { ok: false, error: "Geçersiz istek." };

  const bookSlug = typeof input.bookSlug === "string" ? input.bookSlug : "";
  if (!SLUG_RE.test(bookSlug) || bookSlug.length > 80) return { ok: false, error: "Kitap bulunamadı." };

  const text = cleanText(typeof input.text === "string" ? input.text.slice(0, 2000) : "", { multiline: true });
  if (text.length < 2) return { ok: false, error: "Yorumun biraz kısa kaldı." };
  if (text.length > 500) return { ok: false, error: "Yorum en fazla 500 karakter olabilir." };

  const res = await createComment(bookSlug, text);
  if (!res.ok) {
    if (res.status === 401) return LOGIN_NEEDED;
    return { ok: false, error: res.message };
  }
  return { ok: true, comment: res.data };
}

/* --------------------------------- Profil --------------------------------- */

export type ProfileResult = { ok: true } | { ok: false; error: string; needLogin?: true };

export async function updateProfile(input: { displayName?: string; color?: string; icon?: string }): Promise<ProfileResult> {
  const user = await getCurrentUser();
  if (!user) return LOGIN_NEEDED;
  if (!input || typeof input !== "object") return { ok: false, error: "Geçersiz istek." };
  if (consume(`profil:${user.id}`, 60, 10 * 60_000).limited) return { ok: false, error: "Çok sık değişiklik yapıldı." };

  const patch: { displayName?: string; color?: string; icon?: string } = {};
  if (input.displayName !== undefined) {
    const name = cleanName(input.displayName);
    if (!name) return { ok: false, error: "Görünen ad 2-24 karakter olmalı; harf, rakam, boşluk ve . _ - kullanılabilir." };
    patch.displayName = name;
  }
  if (input.color !== undefined) {
    if (!isAvatarColor(input.color)) return { ok: false, error: "Geçersiz renk." };
    patch.color = input.color;
  }
  if (input.icon !== undefined) {
    if (!isAvatarIcon(input.icon)) return { ok: false, error: "Geçersiz simge." };
    patch.icon = input.icon;
  }

  const res = await updateMyProfile(patch);
  if (!res.ok) return res.status === 401 ? LOGIN_NEEDED : { ok: false, error: res.message };
  return { ok: true };
}

/* ------------------------------ Okuma rafları ------------------------------ */

export type ShelfResult = { ok: true } | { ok: false; error: string; needLogin?: true };

/** Kitabı rafa koyar ya da rafını değiştirir. `status = null` → raftan kaldır. */
export async function updateShelf(bookId: string, status: ShelfStatus | null): Promise<ShelfResult> {
  const user = await getCurrentUser();
  if (!user) return LOGIN_NEEDED;
  if (typeof bookId !== "string" || !UUID_RE.test(bookId)) return { ok: false, error: "Geçersiz istek." };
  if (status !== null && !SHELF_STATUSES.includes(status)) return { ok: false, error: "Geçersiz raf." };
  if (consume(`raf:${user.id}`, 60, 60_000).limited) return { ok: false, error: "Çok hızlı istek gönderildi." };

  const res = status === null ? await removeFromShelf(bookId) : await setShelf(bookId, status);
  if (!res.ok) return res.status === 401 ? LOGIN_NEEDED : { ok: false, error: res.message };
  revalidatePath("/raflarim");
  return { ok: true };
}

/* ------------------------------- Okuma kaydı ------------------------------- */

export type ReadingLogActionResult =
  | { ok: true; result: ReadingLogResult }
  | { ok: false; error: string; needLogin?: true };

/**
 * "Bugün kaç sayfa okudun?" Formla birlikte üretilen `idempotencyKey` backend'e
 * `Idempotency-Key` başlığıyla gider: aynı kayıt iki kez gönderilse de XP bir
 * kez verilir.
 */
export async function logReadingAction(input: {
  bookId: string;
  pages: number;
  idempotencyKey: string;
}): Promise<ReadingLogActionResult> {
  const user = await getCurrentUser();
  if (!user) return LOGIN_NEEDED;
  if (!input || typeof input !== "object") return { ok: false, error: "Geçersiz istek." };
  const { bookId, pages, idempotencyKey } = input;
  if (typeof bookId !== "string" || !UUID_RE.test(bookId) || typeof idempotencyKey !== "string" || !UUID_RE.test(idempotencyKey)) {
    return { ok: false, error: "Geçersiz istek." };
  }
  if (!Number.isInteger(pages) || pages < 1 || pages > 1000) {
    return { ok: false, error: "Sayfa sayısı 1 ile 1000 arasında bir tam sayı olmalı." };
  }
  if (consume(`okuma:${user.id}`, 30, 10 * 60_000).limited) return { ok: false, error: "Çok hızlı istek gönderildi." };

  const res = await logReading(bookId, pages, idempotencyKey);
  if (!res.ok) return res.status === 401 ? LOGIN_NEEDED : { ok: false, error: res.message };
  // Kitap bittiyse "Okudum" rafına taşınır (raf ucu idempotenttir; aynı durum tekrar yazılmaz).
  if (res.data.bookCompleted) await setShelf(bookId, "read");
  revalidatePath("/raflarim");
  revalidatePath("/profil");
  return { ok: true, result: res.data };
}
