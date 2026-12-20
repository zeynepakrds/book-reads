import type { Metadata } from "next";
import Link from "next/link";
import { Download, Search } from "lucide-react";
import { importGoogleBookAction } from "@/app/yonetim/actions";
import { PageTitle } from "@/components/admin/PageTitle";
import { aBtn, aBtnPrimary, aCard, aInput } from "@/components/admin/styles";
import { categories } from "@/lib/categories";
import { requireAdmin } from "@/lib/server/auth";
import { searchCatalog } from "@/lib/server/content";
import { cleanText } from "@/lib/server/validate";

export const metadata: Metadata = { title: "Google Books'tan aktar" };

const NOTES: Record<string, string> = {
  rate_limited: "Google Books araması kısa süreliğine sınırlandı; biraz sonra tekrar dene.",
  quota_exceeded: "Google Books günlük kotası doldu.",
  unavailable: "Google Books'a şu anda ulaşılamıyor.",
};

/**
 * Google Books araması ve kataloğa aktarma (`POST /api/v1/books/import`, yalnızca yönetici).
 * Aktarılan kitabın başlık, yazar, sayfa ve ISBN bilgisi Google'dan gelir; kategori
 * burada seçilir, kapak rengi ve özet sonra düzenleme sayfasında tamamlanır.
 */
export default async function GoogleImportPage({ searchParams }: { searchParams: Promise<{ q?: string; durum?: string }> }) {
  await requireAdmin();
  const params = await searchParams;
  const q = cleanText(typeof params.q === "string" ? params.q : "").slice(0, 100);
  const result = q.length >= 2 ? await searchCatalog(q, "all") : null;

  return (
    <>
      <PageTitle
        title="Google Books'tan aktar"
        description="Kitabı ara, kategorisini seç ve kataloğa ekle. Zaten katalogda olan kitaplar işaretlenir."
        status={params.durum}
      />

      <form action="/yonetim/kitaplar/google" method="get" role="search" className="mb-6 flex max-w-xl gap-2">
        <label className="min-w-0 flex-1">
          <span className="sr-only">Kitap adı, yazar ya da ISBN</span>
          <input name="q" defaultValue={q} minLength={2} maxLength={100} required placeholder="Kitap adı, yazar ya da ISBN" className={`${aInput} mt-0`} />
        </label>
        <button type="submit" className={aBtnPrimary}>
          <Search size={16} aria-hidden /> Ara
        </button>
      </form>

      {result && !result.ok && (
        <p role="alert" className="text-sm font-semibold text-rose">
          {result.message}
        </p>
      )}

      {result?.ok && (
        <>
          {NOTES[result.data.googleStatus] && (
            <p role="status" className="mb-4 text-sm font-semibold text-tang">
              {NOTES[result.data.googleStatus]}
            </p>
          )}
          {result.data.google.length === 0 ? (
            <p className={`${aCard} p-6 text-sm text-ink-soft`}>Google Books&apos;ta sonuç yok.</p>
          ) : (
            <ul className={`${aCard} divide-y divide-line`}>
              {result.data.google.map((g) => (
                <li key={g.googleId} className="flex flex-wrap items-center justify-between gap-3 p-4">
                  <div className="min-w-0 flex-1">
                    <p className="font-semibold">{g.title}</p>
                    <p className="text-sm text-ink-soft">
                      {[g.author, g.year, g.pages ? `${g.pages} sayfa` : null, g.publisher].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                  {g.inCatalog ? (
                    <Link href="/yonetim/kitaplar" className={aBtn}>
                      Katalogda var
                    </Link>
                  ) : (
                    <form action={importGoogleBookAction} className="flex items-center gap-2">
                      <input type="hidden" name="googleId" value={g.googleId} />
                      <label>
                        <span className="sr-only">Kategori</span>
                        <select name="category" defaultValue="" className={`${aInput} mt-0 w-44`}>
                          <option value="">Kategori (sonra)</option>
                          {categories.map((c) => (
                            <option key={c.slug} value={c.slug}>
                              {c.name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <button type="submit" className={aBtnPrimary}>
                        <Download size={15} aria-hidden /> Aktar
                      </button>
                    </form>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </>
  );
}
