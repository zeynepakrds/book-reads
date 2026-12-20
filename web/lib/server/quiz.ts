import "server-only";
import { toBadge } from "@/lib/data/badges";
import type { Badge, PublicQuestion } from "@/lib/types";
import { api } from "./api";
import { toPublicQuestion } from "./content";

/**
 * Meydan okuma turları SUNUCUDA (backend'de) yürütülür:
 * - Süre backend saatiyle ölçülür (tarayıcıdaki sayaç sadece gösterimdir).
 * - Puan backend'de hesaplanır; tarayıcı puan gönderemez.
 * - Her soru bir kez cevaplanır, sıra atlanamaz, aynı soru iki kez puanlanmaz.
 * - Tur bitince XP, oyunlaştırma motorunun quiz kuralıyla (doğru cevap başına
 *   sabit XP, `config/gamification.yaml`) okuma kayıtlarıyla aynı hesaba yazılır.
 *
 * Bu modül yalnızca backend'in `/api/v1/quiz` uçlarını çağırır; fonksiyon adları
 * eski JSON deposu sürümüyle aynıdır.
 */

export const QUIZ_SECONDS = 20;

export type FinishSummary = {
  xpGained: number;
  /** Bu kitabın quiz XP'si daha önceki bir turda alındı; bu turda XP yok (K2: kitap başına bir kez). */
  xpAlreadyAwarded: boolean;
  totalXp: number;
  streak: number;
  newBadges: Badge[];
};

export type AnswerOutcome =
  | { ok: false; error: string }
  | {
      ok: true;
      correct: boolean;
      correctIndex: number;
      explanation: string;
      points: number;
      score: number;
      done: boolean;
      summary?: FinishSummary;
    };

type StartResponse = {
  attempt_id: string;
  mode: "tek" | "duello";
  seconds_per_question: number;
  questions: { id: string; book_slug: string; text: string; options: string[] }[];
};

export type StartOutcome =
  | { ok: true; attemptId: string; questions: PublicQuestion[] }
  | { ok: false; error: string; needLogin?: true };

export async function startAttempt(bookSlug: string, mode: "tek" | "duello"): Promise<StartOutcome> {
  const res = await api<StartResponse>("/api/v1/quiz/attempts", { method: "POST", body: { book_slug: bookSlug, mode } });
  if (!res.ok) {
    if (res.status === 401) return { ok: false, error: "Bunun için giriş yapmalısın.", needLogin: true };
    return { ok: false, error: res.message };
  }
  return { ok: true, attemptId: res.data.attempt_id, questions: res.data.questions.map(toPublicQuestion) };
}

type BackendSummary = {
  xp_gained: number;
  xp_already_awarded: boolean;
  total_xp: number;
  streak: number;
  new_badges: { code: string; title: string; description: string; earned: boolean }[];
};

type AnswerResponse = {
  correct: boolean;
  correct_index: number;
  explanation: string;
  points: number;
  score: number;
  done: boolean;
  summary?: BackendSummary;
};

export async function answerAttempt(attemptId: string, questionId: string, choice: number): Promise<AnswerOutcome> {
  const res = await api<AnswerResponse>(`/api/v1/quiz/attempts/${attemptId}/answers`, {
    method: "POST",
    body: { question_id: questionId, choice },
  });
  if (!res.ok) return { ok: false, error: res.message };
  const d = res.data;
  return {
    ok: true,
    correct: d.correct,
    correctIndex: d.correct_index,
    explanation: d.explanation,
    points: d.points,
    score: d.score,
    done: d.done,
    ...(d.summary && {
      summary: {
        xpGained: d.summary.xp_gained,
        xpAlreadyAwarded: d.summary.xp_already_awarded === true,
        totalXp: d.summary.total_xp,
        streak: d.summary.streak,
        newBadges: d.summary.new_badges.map((b) => toBadge({ ...b, earned: true })),
      },
    }),
  };
}

/** "Sonraki soru"ya basıldığında sürenin backend'de başladığı an. */
export async function openNextQuestion(attemptId: string): Promise<boolean> {
  const res = await api<{ ok: boolean }>(`/api/v1/quiz/attempts/${attemptId}/next`, { method: "POST" });
  return res.ok && res.data.ok;
}
