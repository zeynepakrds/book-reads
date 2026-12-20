import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { BookForm } from "@/components/admin/BookForm";
import { PageTitle } from "@/components/admin/PageTitle";
import { requireAdmin } from "@/lib/server/auth";
import { getBook } from "@/lib/server/content";

export const metadata: Metadata = { title: "Kitabı düzenle" };

export default async function EditBookPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>;
  searchParams: Promise<{ durum?: string }>;
}) {
  await requireAdmin();
  const [{ slug }, { durum }] = await Promise.all([params, searchParams]);
  const book = await getBook(slug);
  if (!book) notFound();

  return (
    <>
      <PageTitle title={`Düzenle: ${book.title}`} status={durum} />
      <BookForm book={book} />
    </>
  );
}
