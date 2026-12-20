import "server-only";
import { cache } from "react";
import { isCategorySlug } from "@/lib/categories";
import type { AvatarIcon, Book, CatalogHit, Comment, CoverPattern, GoogleHit, PublicQuestion } from "@/lib/types";
import { api, unwrap, type ApiResult } from "./api";

/**
 * Sayfaların kullandığı okuma fonksiyonları: kitaplar, sorular, yorumlar.
 * Veri backend'den gelir. Buradan dönen hiçbir soru nesnesinde doğru cevap
 * veya açıklama YOKTUR (backend de göndermez); tarayıcıya güvenle gönderilir.
 */

const PATTERNS: readonly CoverPattern[] = ["grid", "dots", "circle", "sun", "arc", "diag", "stripes", "wave"];

export type BackendBook = {
  id: string;
  slug: string;
  title: string;
  authors: string[];
  published_year: number | null;
  category: string | null;
  page_count: number | null;
  read_minutes: number | null;
  difficulty: number | null;
  cover_url: string | null;
  cover_color: string | null;
  cover_ink: string | null;
  cover_pattern: string | null;
  tagline: string | null;
  summary?: string[];
  ideas?: { title: string; text: string }[];
};

/**
 * Backend kitabını ekrandaki `Book` biçimine çevirir. Google'dan aktarılan
 * kitaplarda kapak rengi/deseni gibi alanlar boş olabilir: varsayılan verilir.
 */
export function toBook(b: BackendBook): Book {
  return {
    id: b.id,
    slug: b.slug,
    title: b.title,
    author: b.authors.join(", "),
    year: b.published_year ?? 0,
    category: b.category && isCategorySlug(b.category) ? b.category : "dunya-klasikleri",
    pages: b.page_count ?? 0,
    readMinutes: b.read_minutes ?? 5,
    difficulty: (b.difficulty === 1 || b.difficulty === 3 ? b.difficulty : 2) as 1 | 2 | 3,
    color: b.cover_color ?? "#5b4cf0",
    ink: b.cover_ink ?? "#ffffff",
    pattern: PATTERNS.includes(b.cover_pattern as CoverPattern) ? (b.cover_pattern as CoverPattern) : "grid",
    tagline: b.tagline ?? "",
    summary: b.summary ?? [],
    ideas: b.ideas ?? [],
  };
}

const PAGE = 100;

/** Katalogdaki tüm kitaplar (özet ve ana fikirler hariç; onlar `getBook`'ta). */
export const getBooks = cache(async (): Promise<Book[]> => {
  const books: Book[] = [];
  for (let offset = 0; ; offset += PAGE) {
    const page = unwrap(
      await api<{ items: BackendBook[]; total: number }>("/api/v1/books", { auth: "none", query: { limit: PAGE, offset } }),
    );
    books.push(...page.items.map(toBook));
    if (books.length >= page.total || page.items.length === 0) return books;
  }
});

export const getBook = cache(async (slug: string): Promise<Book | undefined> => {
  if (!/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug) || slug.length > 80) return undefined;
  const res = await api<BackendBook>(`/api/v1/books/by-slug/${encodeURIComponent(slug)}`, { auth: "none" });
  if (!res.ok && res.status === 404) return undefined;
  return toBook(unwrap(res));
});

type BackendQuestion = { id: string; book_slug: string; text: string; options: string[] };

export function toPublicQuestion(q: BackendQuestion): PublicQuestion {
  return { id: q.id, bookSlug: q.book_slug, text: q.text, options: [...q.options] };
}

export async function getPublicQuestions(bookSlug?: string): Promise<PublicQuestion[]> {
  const res = await api<{ items: BackendQuestion[] }>("/api/v1/quiz/questions", {
    auth: "none",
    query: { book: bookSlug },
  });
  return unwrap(res).items.map(toPublicQuestion);
}

export const getQuestionCounts = cache(async (): Promise<Record<string, number>> =>
  unwrap(await api<Record<string, number>>("/api/v1/quiz/questions/counts", { auth: "none" })),
);

/* --------------------------------- Yorumlar --------------------------------- */

export type BackendComment = {
  id: string;
  book_slug: string;
  author: string;
  username: string | null;
  color: string;
  icon: AvatarIcon | null;
  text: string;
  likes: number;
  created_at: string;
  mine: boolean;
};

export function toComment(c: BackendComment): Comment {
  return {
    id: c.id,
    bookSlug: c.book_slug,
    author: c.author,
    color: c.color,
    ...(c.icon ? { icon: c.icon } : {}),
    text: c.text,
    createdAt: c.created_at,
    likes: c.likes,
    mine: c.mine,
  };
}

/**
 * Üyenin yazdığı yorumlar onun GÜNCEL adı ve avatarıyla gelir (backend).
 * Üyenin iç kimliği tarayıcıya gönderilmez.
 */
export async function getCommentsForBook(bookSlug: string): Promise<Comment[]> {
  const res = await api<{ items: BackendComment[] }>("/api/v1/comments", { query: { book: bookSlug } });
  if (!res.ok && res.status === 404) return [];
  return unwrap(res).items.map(toComment);
}

export async function createComment(bookSlug: string, text: string): Promise<ApiResult<Comment>> {
  const res = await api<BackendComment>("/api/v1/comments", { method: "POST", body: { book_slug: bookSlug, text } });
  return res.ok ? { ...res, data: toComment(res.data) } : res;
}

/* --------------------------------- Arama --------------------------------- */

type SearchResponse = {
  local: { id: string; slug: string; title: string; authors: string[]; page_count: number | null }[];
  google: {
    google_books_id: string;
    title: string;
    authors: string[];
    published_year: number | null;
    page_count: number | null;
    publisher: string | null;
    in_catalog: boolean;
    catalog_id: string | null;
  }[];
  google_status: "ok" | "skipped" | "unavailable" | "quota_exceeded" | "rate_limited";
};

export type SearchOutcome = {
  local: CatalogHit[];
  google: GoogleHit[];
  googleStatus: SearchResponse["google_status"];
};

/** Katalogda ve (istenirse) Google Books'ta arar. Google araması IP başına sınırlıdır. */
export async function searchCatalog(
  query: string,
  source: "local" | "all",
): Promise<ApiResult<SearchOutcome>> {
  const res = await api<SearchResponse>("/api/v1/books/search", {
    auth: "none",
    query: { q: query, source, limit: 10 },
  });
  if (!res.ok) return res;
  return {
    ...res,
    data: {
      local: res.data.local.map((b) => ({ id: b.id, slug: b.slug, title: b.title, author: b.authors.join(", "), pages: b.page_count })),
      google: res.data.google.map((g) => ({
        googleId: g.google_books_id,
        title: g.title,
        author: g.authors.join(", "),
        year: g.published_year,
        pages: g.page_count,
        publisher: g.publisher,
        inCatalog: g.in_catalog ? g.catalog_id : null,
      })),
      googleStatus: res.data.google_status,
    },
  };
}
