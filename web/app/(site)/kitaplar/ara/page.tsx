import type { Metadata } from "next";
import Link from "next/link";
import { Search } from "lucide-react";
import { PageHeader } from "@/components/PageHeader";
import { ShelfButtons } from "@/components/ShelfButtons";
import { btnPrimary, card, container } from "@/components/ui";
import { searchCatalog } from "@/lib/server/content";
import { getShelves } from "@/lib/server/reading";
import { getCurrentUser } from "@/lib/server/users";
import { cleanText } from "@/lib/server/validate";
import type { ShelfStatus } from "@/lib/types";

export const metadata: Metadata = {
  title: "Kitap ara",
  description: "Katalogda ve Google Books'ta kitap ara, rafına ekle.",
};

const GOOGLE_NOTES: Record<string, string> = {
  rate_limited: "Google Books araması kısa süreliğine sınırlandı; biraz sonra tekrar dene. Katalog sonuçları aşağıda.",
  quota_exceeded: "Google Books günlük kotası doldu. Katalog sonuçları aşağıda.",
  unavailable: "Google Books'a şu anda ulaşılamıyor. Katalog sonuçları aşağıda.",
};

export default async function SearchPage({ searchParams }: { searchParams: Promise<{ q?: string; kaynak?: string }> }) {
  const params = await searchParams;
  const q = cleanText(typeof params.q === "string" ? params.q : "").slice(0, 100);
  const source = params.kaynak === "google" ? "all" : "local";
  const user = await getCurrentUser();

  const [result, shelves] = await Promise.all([
    q.length >= 2 ? searchCatalog(q, source) : Promise.resolve(null),
    user ? getShelves() : Promise.resolve([]),
  ]);
  const shelfOf = new Map<string, ShelfStatus>(shelves.map((s) => [s.bookId, s.status]));
  const next = `/kitaplar/ara?q=${encodeURIComponent(q)}${source === "all" ? "&kaynak=google" : ""}`;

  return (
    <div className={`${container} py-12 sm:py-16`}>
      <PageHeader icon={Search} tone="#13a08f" title="Kitap ara" description="Katalogda ara; bulamazsan Google Books'a da bak." />

      <form action="/kitaplar/ara" method="get" role="search" className="mt-8 flex max-w-2xl flex-wrap items-end gap-3">
        <label className="block min-w-0 flex-1">
          <span className="text-sm font-bold text-ink-soft">Kitap adı ya da yazar</span>
          <input
            name="q"
            defaultValue={q}
            minLength={2}
            maxLength={100}
            required
            className="mt-1 block w-full rounded-2xl border-2 border-line bg-card px-4 py-3 font-semibold focus:border-cobalt focus:outline-none"
          />
        </label>
        <label className="flex items-center gap-2 pb-3 text-sm font-semibold">
          <input type="checkbox" name="kaynak" value="google" defaultChecked={source === "all"} className="h-4 w-4" />
          Google Books&apos;ta da ara
        </label>
        <button type="submit" className={btnPrimary}>
          <Search size={18} aria-hidden /> Ara
        </button>
      </form>

      {result && !result.ok && (
        <p role="alert" className="mt-6 text-sm font-semibold text-rose">
          {result.message}
        </p>
      )}

      {result?.ok && (
        <>
          {GOOGLE_NOTES[result.data.googleStatus] && (
            <p role="status" className="mt-6 text-sm font-semibold text-tang">
              {GOOGLE_NOTES[result.data.googleStatus]}
            </p>
          )}

          <section className="mt-10" aria-labelledby="katalog">
            <h2 id="katalog" className="text-xl font-extrabold">
              Katalogda ({result.data.local.length})
            </h2>
            {result.data.local.length === 0 ? (
              <p className="mt-3 text-sm text-ink-soft">Katalogda eşleşen kitap yok.</p>
            ) : (
              <ul className="mt-4 space-y-3">
                {result.data.local.map((b) => (
                  <li key={b.id} className={`${card} flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between`}>
                    <div className="min-w-0">
                      <Link href={`/kitaplar/${b.slug}`} className="font-bold hover:text-link">
                        {b.title}
                      </Link>
                      <p className="text-sm text-ink-soft">
                        {b.author}
                        {b.pages ? ` · ${b.pages} sayfa` : ""}
                      </p>
                    </div>
                    <ShelfButtons bookId={b.id} status={shelfOf.get(b.id) ?? null} loggedIn={Boolean(user)} next={next} compact />
                  </li>
                ))}
              </ul>
            )}
          </section>

          {source === "all" && (
            <section className="mt-10" aria-labelledby="google">
              <h2 id="google" className="text-xl font-extrabold">
                Google Books ({result.data.google.length})
              </h2>
              <p className="mt-1 text-sm text-ink-soft">
                Katalogda olmayan kitapları yöneticiler Google Books&apos;tan kataloğa aktarabilir; aktarılınca rafına ekleyebilirsin.
              </p>
              {result.data.google.length > 0 && (
                <ul className="mt-4 space-y-3">
                  {result.data.google.map((g) => (
                    <li key={g.googleId} className={`${card} flex flex-col gap-2 p-4 sm:flex-row sm:items-center sm:justify-between`}>
                      <div className="min-w-0">
                        <p className="font-bold">{g.title}</p>
                        <p className="text-sm text-ink-soft">
                          {[g.author, g.year, g.pages ? `${g.pages} sayfa` : null, g.publisher].filter(Boolean).join(" · ")}
                        </p>
                      </div>
                      {g.inCatalog ? (
                        <span className="text-sm font-semibold text-teal">Katalogda var</span>
                      ) : (
                        <span className="text-sm text-ink-soft">Katalogda yok</span>
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}
        </>
      )}
    </div>
  );
}
