"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { BookCheck, BookMarked, BookOpen, X } from "lucide-react";
import { updateShelf } from "@/app/actions";
import { SHELF_LABELS } from "@/lib/shelves";
import type { ShelfStatus } from "@/lib/types";
import { cn } from "@/lib/utils";

const ICONS = { want: BookMarked, reading: BookOpen, read: BookCheck } as const;

/**
 * Kitabın rafını seçme düğmeleri (Okuyacağım / Okuyorum / Okudum).
 * Kayıt backend'de (`PUT /api/v1/users/me/books/{id}`); misafire giriş bağlantısı gösterilir.
 */
export function ShelfButtons({
  bookId,
  status,
  loggedIn,
  next,
  compact = false,
}: {
  bookId: string;
  status: ShelfStatus | null;
  loggedIn: boolean;
  /** Girişten sonra dönülecek sayfa. */
  next: string;
  compact?: boolean;
}) {
  const router = useRouter();
  const [current, setCurrent] = useState(status);
  const [error, setError] = useState<string | null>(null);
  const [pending, start] = useTransition();

  if (!loggedIn) {
    return (
      <Link href={`/giris?sonra=${encodeURIComponent(next)}`} className="text-sm font-semibold text-link hover:underline">
        Rafına eklemek için giriş yap
      </Link>
    );
  }

  const choose = (value: ShelfStatus | null) => {
    setError(null);
    const before = current;
    setCurrent(value);
    start(async () => {
      const res = await updateShelf(bookId, value);
      if (!res.ok) {
        setCurrent(before);
        setError(res.error);
        return;
      }
      router.refresh();
    });
  };

  return (
    <div>
      <div role="group" aria-label="Raf" className="flex flex-wrap items-center gap-2">
        {(Object.keys(SHELF_LABELS) as ShelfStatus[]).map((s) => {
          const Icon = ICONS[s];
          const active = current === s;
          return (
            <button
              key={s}
              type="button"
              disabled={pending}
              aria-pressed={active}
              onClick={() => choose(s)}
              className={cn(
                "inline-flex items-center gap-1.5 rounded-full border-2 font-bold transition-colors disabled:opacity-60",
                compact ? "px-3 py-1 text-xs" : "px-4 py-2 text-sm",
                active ? "border-cobalt bg-cobalt text-white" : "border-line bg-card text-ink hover:border-ink/30",
              )}
            >
              <Icon size={compact ? 13 : 15} aria-hidden /> {SHELF_LABELS[s]}
            </button>
          );
        })}
        {current && (
          <button
            type="button"
            disabled={pending}
            onClick={() => choose(null)}
            className={cn(
              "inline-flex items-center gap-1 rounded-full font-semibold text-ink-soft hover:text-rose disabled:opacity-60",
              compact ? "px-2 py-1 text-xs" : "px-3 py-2 text-sm",
            )}
          >
            <X size={compact ? 13 : 15} aria-hidden /> Raftan kaldır
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="mt-2 text-sm font-semibold text-rose">
          {error}
        </p>
      )}
    </div>
  );
}
