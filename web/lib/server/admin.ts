import "server-only";
import type { AvatarIcon, Book, Comment } from "@/lib/types";
import { api, unwrap, type ApiResult } from "./api";
import { toBook, toComment, type BackendBook, type BackendComment } from "./content";

/**
 * Yönetim paneli verileri: backend'in yönetici uçları. Her çağrı yönetici
 * oturumuyla (`auth: "admin"`) yapılır; backend yetkiyi kendisi doğrular.
 * Sayfalar ve eylemler ayrıca `requireAdmin()` çağırır.
 */

const ADMIN = { auth: "admin" as const };

/* --------------------------------- Genel bakış --------------------------------- */

export type AdminStats = {
  books: number;
  questions: number;
  comments: number;
  commentsToday: number;
  users: number;
  usersToday: number;
  thinBooks: { slug: string; title: string; count: number }[];
  perBook: Map<string, { questions: number; comments: number }>;
};

type BackendStats = {
  books: number;
  questions: number;
  comments: number;
  comments_today: number;
  users: number;
  users_today: number;
  thin_books: { slug: string; title: string; count: number }[];
  per_book: { slug: string; questions: number; comments: number }[];
};

export async function getAdminStats(): Promise<AdminStats> {
  const s = unwrap(await api<BackendStats>("/api/v1/admin/stats", ADMIN));
  return {
    books: s.books,
    questions: s.questions,
    comments: s.comments,
    commentsToday: s.comments_today,
    users: s.users,
    usersToday: s.users_today,
    thinBooks: s.thin_books,
    perBook: new Map(s.per_book.map((b) => [b.slug, { questions: b.questions, comments: b.comments }])),
  };
}

/* --------------------------------- Kitaplar --------------------------------- */

/** Kitap formunun backend'e giden alanları (Google'dan gelen alanlara dokunulmaz). */
export type BookInput = Omit<Book, "id" | "slug"> & { slug?: string };

function bookPayload(b: BookInput) {
  return {
    title: b.title,
    authors: [b.author],
    published_year: b.year,
    category: b.category,
    page_count: b.pages,
    read_minutes: b.readMinutes,
    difficulty: b.difficulty,
    cover_color: b.color,
    cover_ink: b.ink,
    cover_pattern: b.pattern,
    tagline: b.tagline,
    summary: b.summary,
    ideas: b.ideas,
  };
}

export async function createBook(b: BookInput): Promise<ApiResult<Book>> {
  const res = await api<BackendBook>("/api/v1/books", { ...ADMIN, method: "POST", body: { ...bookPayload(b), slug: b.slug } });
  return res.ok ? { ...res, data: toBook(res.data) } : res;
}

export async function updateBook(id: string, b: BookInput): Promise<ApiResult<Book>> {
  const res = await api<BackendBook>(`/api/v1/books/${id}`, { ...ADMIN, method: "PATCH", body: bookPayload(b) });
  return res.ok ? { ...res, data: toBook(res.data) } : res;
}

export async function deleteBook(id: string) {
  return api(`/api/v1/admin/books/${id}`, { ...ADMIN, method: "DELETE" });
}

/** Google Books'tan kataloğa aktarır (yalnızca yönetici). */
export async function importGoogleBook(googleId: string, category?: string): Promise<ApiResult<Book>> {
  const res = await api<BackendBook>("/api/v1/books/import", {
    ...ADMIN,
    method: "POST",
    body: { google_books_id: googleId, ...(category ? { category } : {}) },
  });
  return res.ok ? { ...res, data: toBook(res.data) } : res;
}

/* --------------------------------- Sorular --------------------------------- */

export type AdminQuestion = {
  id: string;
  bookSlug: string;
  text: string;
  options: string[];
  correct: number;
  explanation: string;
};

type BackendAdminQuestion = {
  id: string;
  book_slug: string;
  text: string;
  options: string[];
  correct_index: number;
  explanation: string;
};

const toAdminQuestion = (q: BackendAdminQuestion): AdminQuestion => ({
  id: q.id,
  bookSlug: q.book_slug,
  text: q.text,
  options: [...q.options],
  correct: q.correct_index,
  explanation: q.explanation,
});

export async function listAdminQuestions(bookSlug?: string): Promise<AdminQuestion[]> {
  const res = await api<{ items: BackendAdminQuestion[] }>("/api/v1/admin/questions", { ...ADMIN, query: { book: bookSlug } });
  if (!res.ok && res.status === 404) return [];
  return unwrap(res).items.map(toAdminQuestion);
}

export async function getAdminQuestion(id: string): Promise<AdminQuestion | undefined> {
  return (await listAdminQuestions()).find((q) => q.id === id);
}

export type QuestionInput = Omit<AdminQuestion, "id">;

const questionPayload = (q: QuestionInput) => ({
  book_slug: q.bookSlug,
  text: q.text,
  options: q.options,
  correct_index: q.correct,
  explanation: q.explanation,
});

export async function saveQuestion(id: string | null, q: QuestionInput) {
  return id
    ? api<BackendAdminQuestion>(`/api/v1/admin/questions/${id}`, { ...ADMIN, method: "PATCH", body: questionPayload(q) })
    : api<BackendAdminQuestion>("/api/v1/admin/questions", { ...ADMIN, method: "POST", body: questionPayload(q) });
}

export async function deleteQuestion(id: string) {
  return api(`/api/v1/admin/questions/${id}`, { ...ADMIN, method: "DELETE" });
}

/* --------------------------------- Yorumlar --------------------------------- */

const COMMENT_PAGE = 100;

/** En yeniler üstte. Panel en fazla son 500 yorumu gösterir. */
export async function listAdminComments(bookSlug?: string): Promise<{ total: number; items: Comment[] }> {
  const items: Comment[] = [];
  let total = 0;
  for (let page = 1; page <= 5; page++) {
    const res = await api<{ items: BackendComment[]; total: number }>("/api/v1/admin/comments", {
      ...ADMIN,
      query: { book: bookSlug, page, size: COMMENT_PAGE },
    });
    if (!res.ok && res.status === 404) return { total: 0, items: [] };
    const data = unwrap(res);
    total = data.total;
    items.push(...data.items.map(toComment));
    if (items.length >= total || data.items.length < COMMENT_PAGE) break;
  }
  return { total, items };
}

export async function deleteComment(id: string) {
  return api(`/api/v1/admin/comments/${id}`, { ...ADMIN, method: "DELETE" });
}

/* --------------------------------- Üyeler --------------------------------- */

export type AdminMember = {
  id: string;
  username: string;
  email: string;
  displayName: string;
  color: string;
  icon: AvatarIcon;
  role: "member" | "admin";
  createdAt: number;
  lastLoginAt: number | null;
  sessions: number;
  comments: number;
};

type BackendMember = {
  id: string;
  username: string;
  email: string;
  display_name: string;
  avatar_color: string;
  avatar_icon: AvatarIcon;
  role: "member" | "admin";
  created_at: string;
  last_login_at: string | null;
  open_sessions: number;
  comments: number;
};

/** Şifre özetleri backend'den hiç gelmez. */
export async function listMembers(): Promise<{ total: number; items: AdminMember[] }> {
  const data = unwrap(await api<{ items: BackendMember[]; total: number }>("/api/v1/admin/users", { ...ADMIN, query: { size: 200 } }));
  return {
    total: data.total,
    items: data.items.map((u) => ({
      id: u.id,
      username: u.username,
      email: u.email,
      displayName: u.display_name,
      color: u.avatar_color,
      icon: u.avatar_icon,
      role: u.role,
      createdAt: Date.parse(u.created_at),
      lastLoginAt: u.last_login_at ? Date.parse(u.last_login_at) : null,
      sessions: u.open_sessions,
      comments: u.comments,
    })),
  };
}

export async function revokeMemberSessions(id: string) {
  return api<{ revoked: number }>(`/api/v1/admin/users/${id}/sessions`, { ...ADMIN, method: "DELETE" });
}

export async function deleteMember(id: string) {
  return api(`/api/v1/admin/users/${id}`, { ...ADMIN, method: "DELETE" });
}
