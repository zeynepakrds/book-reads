import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PageTitle } from "@/components/admin/PageTitle";
import { QuestionForm } from "@/components/admin/QuestionForm";
import { getAdminQuestion } from "@/lib/server/admin";
import { requireAdmin } from "@/lib/server/auth";
import { getBooks } from "@/lib/server/content";
import { UUID_RE } from "@/lib/server/validate";

export const metadata: Metadata = { title: "Soruyu düzenle" };

export default async function EditQuestionPage({ params }: { params: Promise<{ id: string }> }) {
  await requireAdmin();
  const { id } = await params;
  if (!UUID_RE.test(id)) notFound();
  const [allBooks, question] = await Promise.all([getBooks(), getAdminQuestion(id)]);
  if (!question) notFound();
  const books = allBooks.map((b) => ({ slug: b.slug, title: b.title }));

  return (
    <>
      <PageTitle title="Soruyu düzenle" />
      <QuestionForm books={books} question={{ ...question, options: [...question.options] }} />
    </>
  );
}
