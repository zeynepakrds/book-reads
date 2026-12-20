"use server";

import { randomInt } from "node:crypto";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { categories } from "@/lib/categories";
import {
  createBook,
  deleteBook,
  deleteComment,
  deleteMember,
  deleteQuestion,
  importGoogleBook,
  revokeMemberSessions,
  saveQuestion,
  updateBook,
} from "@/lib/server/admin";
import { createSession, destroyCurrentSession, destroyOtherSessions, requireAdmin } from "@/lib/server/auth";
import { check, record, reset } from "@/lib/server/rate-limit";
import { clientIp } from "@/lib/server/request";
import { cleanText, Form, mapFields, SLUG_RE, UUID_RE } from "@/lib/server/validate";
import type { Book, CoverPattern } from "@/lib/types";
import { slugify } from "@/lib/utils";

/**
 * Yönetim paneli sunucu eylemleri.
 *
 * GÜVENLİK: Bu dosyadaki her fonksiyon internetten çağrılabilir bir uç
 * noktadır. Bu yüzden `loginAction` dışındaki HER eylem ilk satırında
 * `requireAdmin()` çağırır; oturum yoksa hiçbir şey yapmadan giriş
 * sayfasına yönlendirir. Next.js ayrıca sunucu eylemlerinde istek kaynağını
 * (Origin) kontrol eder: başka bir siteden gelen sahte form gönderimleri
 * (CSRF) reddedilir. Oturum çerezi de SameSite=Strict'tir.
 *
 * Veri backend'e yazılır; backend her isteği yönetici oturumuyla yeniden
 * doğrular. Yönetici, `users.role = admin` olan bir üyedir.
 */

export type FormState = {
  error?: string;
  fieldErrors?: Record<string, string>;
  values?: Record<string, string>;
};

const LOGIN_WINDOW = 15 * 60_000;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function snapshot(fd: FormData) {
  const values: Record<string, string> = {};
  for (const [k, v] of fd.entries()) {
    if (typeof v === "string" && !k.startsWith("$")) values[k] = v.slice(0, 4000);
  }
  return values;
}

/* ----------------------------- Giriş / çıkış ----------------------------- */

export type LoginState = { error?: string; username?: string };

export async function loginAction(_prev: LoginState, fd: FormData): Promise<LoginState> {
  const rawUser = fd.get("kullanici");
  const rawPass = fd.get("sifre");
  const username = cleanText(typeof rawUser === "string" ? rawUser : "").slice(0, 254);
  const password = typeof rawPass === "string" ? rawPass.slice(0, 256) : "";

  // Üç ayrı sınır: aynı IP'den, aynı kullanıcı adına ve toplamda yapılan hatalı denemeler.
  // Backend de kendi sınırlarını ayrıca uygular.
  const ip = await clientIp();
  const limits = [
    { key: `giris:ip:${ip}`, max: 5 },
    { key: `giris:ad:${username.toLocaleLowerCase("tr")}`, max: 10 },
    { key: "giris:hepsi", max: 50 },
  ];
  const blocked = limits.map((l) => check(l.key, l.max, LOGIN_WINDOW)).find((r) => r.limited);
  if (blocked) {
    const minutes = Math.ceil(blocked.retryAfterMs / 60_000);
    return { error: `Çok fazla hatalı deneme yapıldı. ${minutes} dakika sonra tekrar dene.`, username };
  }

  if (!username || !password) return { error: "Kullanıcı adı ve şifre gerekli.", username };

  const result = await createSession(username, password);
  if (!result.ok) {
    if (result.status === 429) return { error: "Çok fazla hatalı deneme yapıldı. Biraz sonra tekrar dene.", username };
    if (result.status >= 500) return { error: result.message, username };
    for (const l of limits) record(l.key);
    // Rastgele kısa bekleme: otomatik deneme araçlarını yavaşlatır.
    await sleep(350 + randomInt(400));
    // Hangi alanın yanlış olduğu (ya da hesabın yönetici olmadığı) bilerek söylenmez.
    return { error: "Kullanıcı adı veya şifre hatalı.", username };
  }

  reset(limits[0].key);
  reset(limits[1].key);
  redirect("/yonetim");
}

export async function logoutAction() {
  await destroyCurrentSession();
  redirect("/yonetim/giris?durum=cikis");
}

export async function revokeOtherSessionsAction() {
  await requireAdmin();
  await destroyOtherSessions();
  redirect("/yonetim/guvenlik?durum=oturumlar-kapatildi");
}

/* --------------------------------- Kitaplar --------------------------------- */

const PATTERNS: readonly CoverPattern[] = ["grid", "dots", "circle", "sun", "arc", "diag", "stripes", "wave"];
const INKS = ["#ffffff", "#26213f"] as const;
const CATEGORY_SLUGS = categories.map((c) => c.slug);

export async function saveBookAction(_prev: FormState, fd: FormData): Promise<FormState> {
  await requireAdmin();
  const f = new Form(fd);
  const editing = fd.get("mod") === "duzenle";

  const title = f.text("title", "Başlık", 1, 80);
  const author = f.text("author", "Yazar", 2, 80);
  const year = f.int("year", "Yayın yılı", -800, new Date().getFullYear() + 1);
  const category = f.oneOf("category", "kategori", CATEGORY_SLUGS);
  const pages = f.int("pages", "Sayfa sayısı", 1, 10000);
  const readMinutes = f.int("readMinutes", "Okuma süresi", 1, 60);
  const difficulty = f.int("difficulty", "Zorluk", 1, 3) as 1 | 2 | 3;
  const color = f.hexColor("color", "Kapak rengi");
  const ink = f.oneOf("ink", "yazı rengi", INKS);
  const pattern = f.oneOf("pattern", "desen", PATTERNS);
  const tagline = f.text("tagline", "Kısa tanıtım", 5, 160);
  const summaryText = f.text("summary", "Özet", 40, 3000, { multiline: true });

  const summary = summaryText.split(/\n\s*\n/).map((p) => p.replace(/\n/g, " ").trim()).filter(Boolean);
  if (!f.errors.summary && summary.length > 6) f.errors.summary = "Özet en fazla 6 paragraf olabilir.";

  const ideas: Book["ideas"] = [];
  for (let i = 1; i <= 4; i++) {
    const t = cleanText(f.raw(`idea${i}Title`)).slice(0, 200);
    const x = cleanText(f.raw(`idea${i}Text`)).slice(0, 600);
    if (!t && !x) continue;
    if (!t || !x) f.errors[`idea${i}`] = "Başlık ve açıklamanın ikisi de dolu olmalı.";
    else if (t.length > 60 || x.length > 240) f.errors[`idea${i}`] = "Başlık en fazla 60, açıklama en fazla 240 karakter.";
    else ideas.push({ title: t, text: x });
  }
  if (ideas.length === 0 && !Object.keys(f.errors).some((k) => k.startsWith("idea"))) {
    f.errors.idea1 = "En az bir ana fikir ekle.";
  }

  let slug = "";
  const id = f.raw("id");
  if (editing) {
    if (!UUID_RE.test(id)) return { error: "Düzenlenen kitap bulunamadı." };
  } else {
    slug = (f.raw("slug").trim() || slugify(title)).toLowerCase();
    if (!SLUG_RE.test(slug) || slug.length > 60) {
      f.errors.slug = "Sadece küçük harf, rakam ve tire kullanılabilir (en fazla 60 karakter).";
    }
  }

  if (!f.ok) {
    return { error: "Formda düzeltilmesi gereken alanlar var.", fieldErrors: f.errors, values: snapshot(fd) };
  }

  const input = { title, author, year, category, pages, readMinutes, difficulty, color, ink, pattern, tagline, summary, ideas };
  const res = editing ? await updateBook(id, input) : await createBook({ ...input, slug });

  if (!res.ok) {
    if (res.status === 404) return { error: "Bu kitap artık yok; silinmiş olabilir." };
    if (res.code === "slug_taken") {
      return { error: res.message, fieldErrors: { slug: "Başka bir adres seç." }, values: snapshot(fd) };
    }
    const fe = mapFields(res.fields, BOOK_FIELDS);
    return { error: res.message, fieldErrors: fe, values: snapshot(fd) };
  }

  revalidatePath("/", "layout");
  redirect(`/yonetim/kitaplar?durum=${editing ? "guncellendi" : "eklendi"}`);
}

/** Backend alan adı → formdaki alan adı. */
const BOOK_FIELDS: Record<string, string> = {
  authors: "author",
  published_year: "year",
  page_count: "pages",
  read_minutes: "readMinutes",
  cover_color: "color",
  cover_ink: "ink",
  cover_pattern: "pattern",
  ideas: "idea1",
};

export async function deleteBookAction(fd: FormData) {
  await requireAdmin();
  const id = fd.get("id");
  if (typeof id !== "string" || !UUID_RE.test(id)) redirect("/yonetim/kitaplar");

  const res = await deleteBook(id);
  revalidatePath("/", "layout");
  // Okuma kaydı ya da rafta kaydı olan kitap silinmez (üyelerin XP geçmişi).
  if (!res.ok && res.status === 409) redirect("/yonetim/kitaplar?durum=kullanimda");
  redirect("/yonetim/kitaplar?durum=silindi");
}

/** Google Books araması sonucundan kataloğa aktarır. */
export async function importGoogleBookAction(fd: FormData) {
  await requireAdmin();
  const googleId = fd.get("googleId");
  const category = fd.get("category");
  if (typeof googleId !== "string" || !/^[A-Za-z0-9_-]{1,32}$/.test(googleId)) redirect("/yonetim/kitaplar/google");
  const cat = typeof category === "string" && (CATEGORY_SLUGS as string[]).includes(category) ? category : undefined;

  const res = await importGoogleBook(googleId, cat);
  if (!res.ok) {
    const durum = res.status === 409 ? "zaten-var" : res.status === 429 ? "sinir" : "aktarilamadi";
    redirect(`/yonetim/kitaplar/google?durum=${durum}`);
  }
  revalidatePath("/", "layout");
  redirect(`/yonetim/kitaplar/${res.data.slug}?durum=aktarildi`);
}

/* --------------------------------- Sorular --------------------------------- */

export async function saveQuestionAction(_prev: FormState, fd: FormData): Promise<FormState> {
  await requireAdmin();
  const f = new Form(fd);
  const editing = fd.get("mod") === "duzenle";

  const bookSlug = f.raw("bookSlug");
  if (!SLUG_RE.test(bookSlug)) f.errors.bookSlug = "Bir kitap seç.";
  const text = f.text("text", "Soru", 5, 300);
  const options = [0, 1, 2, 3].map((i) => f.text(`o${i}`, `${"ABCD"[i]} şıkkı`, 1, 120));
  const correct = f.int("correct", "Doğru cevap", 0, 3);
  const explanation = f.text("explanation", "Açıklama", 5, 400);

  const seen = new Set<string>();
  options.forEach((o, i) => {
    const key = o.toLocaleLowerCase("tr");
    if (o && seen.has(key)) f.errors[`o${i}`] = "Şıklar birbirinden farklı olmalı.";
    seen.add(key);
  });

  const id = editing ? f.raw("id") : null;
  if (id !== null && !UUID_RE.test(id)) return { error: "Geçersiz soru." };

  if (!f.ok) {
    return { error: "Formda düzeltilmesi gereken alanlar var.", fieldErrors: f.errors, values: snapshot(fd) };
  }

  const res = await saveQuestion(id, { bookSlug, text, options, correct, explanation });
  if (!res.ok) {
    if (res.code === "book_not_found") {
      return { error: "Seçilen kitap bulunamadı.", fieldErrors: { bookSlug: "Bir kitap seç." }, values: snapshot(fd) };
    }
    if (res.status === 404) return { error: "Bu soru artık yok; silinmiş olabilir." };
    const fe = mapFields(res.fields, { book_slug: "bookSlug", correct_index: "correct", "0": "o0", "1": "o1", "2": "o2", "3": "o3" });
    return { error: res.message, fieldErrors: fe, values: snapshot(fd) };
  }

  revalidatePath("/", "layout");
  redirect(`/yonetim/sorular?kitap=${bookSlug}&durum=${editing ? "guncellendi" : "eklendi"}`);
}

export async function deleteQuestionAction(fd: FormData) {
  await requireAdmin();
  const id = fd.get("id");
  const filter = fd.get("kitap");
  if (typeof id !== "string" || !UUID_RE.test(id)) redirect("/yonetim/sorular");

  await deleteQuestion(id);
  revalidatePath("/", "layout");
  const keep = typeof filter === "string" && SLUG_RE.test(filter) ? `kitap=${filter}&` : "";
  redirect(`/yonetim/sorular?${keep}durum=silindi`);
}

/* --------------------------------- Yorumlar --------------------------------- */

export async function deleteCommentAction(fd: FormData) {
  await requireAdmin();
  const id = fd.get("id");
  const filter = fd.get("kitap");
  if (typeof id !== "string" || !UUID_RE.test(id)) redirect("/yonetim/yorumlar");

  await deleteComment(id);
  revalidatePath("/", "layout");
  const keep = typeof filter === "string" && SLUG_RE.test(filter) ? `kitap=${filter}&` : "";
  redirect(`/yonetim/yorumlar?${keep}durum=silindi`);
}

/* --------------------------------- Üyeler --------------------------------- */

export async function revokeUserSessionsAction(fd: FormData) {
  await requireAdmin();
  const id = fd.get("id");
  if (typeof id !== "string" || !UUID_RE.test(id)) redirect("/yonetim/uyeler");
  await revokeMemberSessions(id);
  redirect("/yonetim/uyeler?durum=oturumlar-kapatildi");
}

export async function deleteUserAction(fd: FormData) {
  await requireAdmin();
  const id = fd.get("id");
  if (typeof id !== "string" || !UUID_RE.test(id)) redirect("/yonetim/uyeler");
  const res = await deleteMember(id);
  revalidatePath("/", "layout");
  // Kendini ya da başka bir yöneticiyi silmek backend'de engellidir (409).
  if (!res.ok && res.status === 409) redirect("/yonetim/uyeler?durum=silinemez");
  redirect("/yonetim/uyeler?durum=silindi");
}
