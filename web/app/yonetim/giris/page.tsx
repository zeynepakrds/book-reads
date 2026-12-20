import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { aCard } from "@/components/admin/styles";
import { LoginForm } from "@/components/admin/LoginForm";
import { LogoMark } from "@/components/Logo";
import { getAdminSession } from "@/lib/server/auth";

export const metadata: Metadata = { title: "Giriş" };

export default async function AdminLoginPage({ searchParams }: { searchParams: Promise<{ durum?: string }> }) {
  if (await getAdminSession()) redirect("/yonetim");
  const { durum } = await searchParams;

  return (
    <main className="flex min-h-screen items-center justify-center px-5 py-12">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2">
          <LogoMark />
          <span className="text-xl font-bold">Ayraç Yönetim</span>
        </div>

        <div className={`${aCard} p-6`}>
          <h1 className="text-lg font-bold">Yönetici girişi</h1>
          <p className="mt-1 text-sm text-ink-soft">Yönetici rolü olan hesabının kullanıcı adını (ya da e-postasını) ve şifresini gir.</p>

          {durum === "cikis" && (
            <p role="status" className="mt-4 rounded-lg border border-teal/30 bg-teal/10 px-3 py-2 text-sm font-semibold text-teal">
              Güvenli bir şekilde çıkış yaptın.
            </p>
          )}

          <div className="mt-5">
            <LoginForm />
          </div>
        </div>

        <p className="mt-4 flex items-center justify-center gap-1.5 text-xs text-ink-soft">
          <ShieldCheck size={14} aria-hidden /> Hatalı denemeler sınırlanır.
        </p>
        <p className="mt-2 text-center text-sm">
          <Link href="/" className="font-semibold text-link hover:underline">
            Siteye dön
          </Link>
        </p>
      </div>
    </main>
  );
}
