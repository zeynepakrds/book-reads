import type { Metadata } from "next";
import Link from "next/link";
import { BookMarked, Search } from "lucide-react";
import { BookCover } from "@/components/BookCover";
import { PageHeader } from "@/components/PageHeader";
import { ReadingLogForm } from "@/components/ReadingLogForm";
import { ShelfButtons } from "@/components/ShelfButtons";
import { SHELF_LABELS } from "@/lib/shelves";
import { btnPrimary, btnSecondary, card, container } from "@/components/ui";
import { getShelves } from "@/lib/server/reading";
import { getGamification, requireUser } from "@/lib/server/users";
import type { ShelfItem, ShelfStatus } from "@/lib/types";

export const metadata: Metadata = {
  title: "Raflarım",
  description: "Okuyacağın, okuduğun ve bitirdiğin kitaplar; günlük okuma kaydın.",
};

const ORDER: ShelfStatus[] = ["reading", "want", "read"];

const EMPTY: Record<ShelfStatus, string> = {
  reading: "Şu an okuduğun bir kitap yok. Bir kitabı “Okuyorum” rafına koy, her gün kaç sayfa okuduğunu buradan kaydet.",
  want: "Okumak istediğin kitapları buraya ekle.",
  read: "Bitirdiğin kitaplar burada birikir.",
};

function ShelfRow({ item }: { item: ShelfItem }) {
  return (
    <li className={`${card} flex flex-col gap-4 p-4 sm:flex-row sm:items-start`}>
      <Link href={`/kitaplar/${item.slug}`} className="w-16 shrink-0" aria-hidden tabIndex={-1}>
        <BookCover book={item} size="xs" />
      </Link>
      <div className="min-w-0 flex-1 space-y-3">
        <div>
          <Link href={`/kitaplar/${item.slug}`} className="font-bold leading-snug hover:text-link">
            {item.title}
          </Link>
          <p className="text-sm text-ink-soft">
            {item.author}
            {item.pages ? ` · ${item.pages} sayfa` : ""}
          </p>
        </div>
        <ShelfButtons bookId={item.bookId} status={item.status} loggedIn next="/raflarim" compact />
        {item.status === "reading" && <ReadingLogForm bookId={item.bookId} bookTitle={item.title} />}
      </div>
    </li>
  );
}

export default async function ShelvesPage() {
  await requireUser("/raflarim");
  const [items, g] = await Promise.all([getShelves(), getGamification()]);
  const byStatus = new Map<ShelfStatus, ShelfItem[]>(ORDER.map((s) => [s, items.filter((i) => i.status === s)]));

  return (
    <div className={`${container} py-12 sm:py-16`}>
      <PageHeader
        icon={BookMarked}
        tone="#5b4cf0"
        title="Raflarım"
        description="Okuduğun kitabı seç, bugün kaç sayfa okuduğunu yaz: XP, seri ve rozetler hesabına işlenir."
      />

      {g && (
        <p className="mt-6 text-sm font-semibold text-ink-soft">
          Bugün {g.today.pagesRead} / {g.today.dailyTargetPages} sayfa · {g.streak.current} günlük seri ·{" "}
          {g.totalXp.toLocaleString("tr-TR")} XP
        </p>
      )}

      <div className="mt-6 flex flex-wrap gap-3">
        <Link href="/kitaplar/ara" className={btnPrimary}>
          <Search size={18} aria-hidden /> Kitap ara
        </Link>
        <Link href="/kitaplar" className={btnSecondary}>
          Kataloğa göz at
        </Link>
      </div>

      {ORDER.map((status) => {
        const list = byStatus.get(status) ?? [];
        return (
          <section key={status} className="mt-12" aria-labelledby={`raf-${status}`}>
            <h2 id={`raf-${status}`} className="text-2xl font-extrabold tracking-tight">
              {SHELF_LABELS[status]}
              <span className="ml-3 rounded-full bg-wall px-3 py-1 align-middle text-base font-bold">{list.length}</span>
            </h2>
            {list.length === 0 ? (
              <p className="mt-4 text-sm text-ink-soft">{EMPTY[status]}</p>
            ) : (
              <ul className="mt-6 space-y-4">
                {list.map((item) => (
                  <ShelfRow key={item.bookId} item={item} />
                ))}
              </ul>
            )}
          </section>
        );
      })}
    </div>
  );
}
