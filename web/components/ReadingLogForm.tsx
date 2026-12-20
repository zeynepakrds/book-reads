"use client";

import { useRouter } from "next/navigation";
import { useRef, useState, useTransition } from "react";
import { Flame, PartyPopper, Sparkles } from "lucide-react";
import { logReadingAction } from "@/app/actions";
import { BadgeMedal } from "@/components/BadgeMedal";
import { btnPrimary } from "@/components/ui";
import type { ReadingLogResult } from "@/lib/types";

function newKey() {
  const c: Crypto = globalThis.crypto;
  if (typeof c.randomUUID === "function") return c.randomUUID();
  // randomUUID yalnızca güvenli bağlamda (https/localhost) var: rastgele baytlardan UUID v4.
  const b = c.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 0x0f) | 0x40;
  b[8] = (b[8] & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

/**
 * "Bugün kaç sayfa okudun?" formu (`POST /api/v1/reading-logs`).
 *
 * Her kayıt bir `Idempotency-Key` ile gider. Aynı kayıt (aynı sayfa sayısı)
 * yeniden gönderilirse (çift tık, bağlantı kopması) aynı anahtar kullanılır ve
 * backend XP'yi ikinci kez vermez. Kayıt başarılı olunca ya da sayfa sayısı
 * değişince yeni bir anahtar üretilir.
 */
export function ReadingLogForm({ bookId, bookTitle }: { bookId: string; bookTitle: string }) {
  const router = useRouter();
  const [pages, setPages] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ReadingLogResult | null>(null);
  const [pending, start] = useTransition();
  const attempt = useRef<{ key: string; pages: number } | null>(null);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (pending) return;
    setError(null);
    const n = Number(pages);
    if (!/^\d+$/.test(pages.trim()) || n < 1 || n > 1000) {
      setError("1 ile 1000 arasında bir sayfa sayısı yaz.");
      return;
    }
    if (!attempt.current || attempt.current.pages !== n) attempt.current = { key: newKey(), pages: n };
    const { key } = attempt.current;
    start(async () => {
      const res = await logReadingAction({ bookId, pages: n, idempotencyKey: key });
      if (!res.ok) {
        setError(res.error);
        return;
      }
      attempt.current = null;
      setResult(res.result);
      setPages("");
      router.refresh();
    });
  };

  return (
    <div>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2" noValidate>
        <label className="block">
          <span className="text-xs font-bold text-ink-soft">Bugün kaç sayfa okudun?</span>
          <input
            name="sayfa"
            type="number"
            inputMode="numeric"
            min={1}
            max={1000}
            value={pages}
            onChange={(e) => setPages(e.target.value)}
            aria-label={`${bookTitle}: bugün okunan sayfa`}
            className="mt-1 block w-28 rounded-xl border-2 border-line bg-card px-3 py-2 font-bold tabular-nums focus:border-cobalt focus:outline-none"
          />
        </label>
        <button type="submit" disabled={pending} className={`${btnPrimary} !px-5 !py-2.5`}>
          {pending ? "Kaydediliyor…" : "Kaydet"}
        </button>
      </form>

      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold text-rose">
          {error}
        </p>
      )}

      {result && (
        <div role="status" className="mt-3 rounded-2xl border border-teal/30 bg-teal/10 p-4 text-sm">
          <p className="flex flex-wrap items-center gap-x-4 gap-y-1 font-bold">
            <span className="inline-flex items-center gap-1.5 text-teal">
              <Sparkles size={16} aria-hidden /> +{result.earnedXp} XP
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Flame size={16} className="text-rose" aria-hidden /> {result.streak} günlük seri
              {result.streakExtended && " (uzadı!)"}
            </span>
            <span>
              Seviye {result.level}
              {result.leveledUp && " · seviye atladın!"}
            </span>
          </p>
          <p className="mt-1 text-xs text-ink-soft">
            Temel {result.breakdown.baseXp} · hedef bonusu {result.breakdown.targetBonusXp} · seri bonusu{" "}
            {result.breakdown.streakBonusXp} · kitap bitirme {result.breakdown.bookCompletionXp} · toplam{" "}
            {result.totalXp.toLocaleString("tr-TR")} XP
          </p>
          {result.bookCompleted && (
            <p className="mt-2 inline-flex items-center gap-1.5 font-bold">
              <PartyPopper size={16} aria-hidden /> Kitabı bitirdin, &quot;Okudum&quot; rafına taşındı.
            </p>
          )}
          {result.newBadges.length > 0 && (
            <div className="mt-3">
              <p className="font-bold">Yeni rozet!</p>
              <ul className="mt-2 flex flex-wrap gap-4">
                {result.newBadges.map((b) => (
                  <li key={b.id} className="flex items-center gap-2">
                    <BadgeMedal badge={b} size={44} />
                    <span>
                      <span className="block font-bold">{b.name}</span>
                      <span className="text-xs text-ink-soft">{b.hint}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
