import type { Metadata } from "next";
import Link from "next/link";
import { BookOpen, Flame, Library, Pencil, Snowflake, Sparkles, Target, Trophy } from "lucide-react";
import { BadgeMedal } from "@/components/BadgeMedal";
import { LogoMark } from "@/components/Logo";
import { MyAvatar, MyName } from "@/components/MyAvatar";
import { Reveal } from "@/components/Reveal";
import { XpBar } from "@/components/XpBar";
import { btnPrimary, btnSecondary, card, container } from "@/components/ui";
import { getCurrentUser, getGamification } from "@/lib/server/users";

export const metadata: Metadata = {
  title: "Profilim",
  description: "Seviyen, serin, rozetlerin ve ilerlemen.",
};

function GuestProfile() {
  return (
    <div className={`${container} py-16`}>
      <div className="bg-hero mx-auto flex max-w-2xl flex-col items-center rounded-[36px] border border-line px-6 py-14 text-center">
        <LogoMark className="anim-bob h-24 w-20" />
        <h1 className="mt-6 text-3xl font-extrabold tracking-tight sm:text-4xl">Burası senin rafın olacak</h1>
        <p className="mt-3 max-w-md font-reading text-lg leading-8 text-ink-soft">
          Üye olunca seviyen, serin ve kazandığın rozetler burada birikir. Hepsi hesabında güvende durur.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Link href="/uye-ol?sonra=%2Fprofil" className={btnPrimary}>
            <Sparkles size={18} aria-hidden /> Üye ol
          </Link>
          <Link href="/giris?sonra=%2Fprofil" className={btnSecondary}>
            Giriş yap
          </Link>
        </div>
      </div>
    </div>
  );
}

/**
 * Profil: bütün sayılar backend'in oyunlaştırma motorundan gelir
 * (`GET /api/v1/gamification/me`). Web hiçbir şeyi kendisi hesaplamaz.
 */
export default async function ProfilePage() {
  const [user, g] = await Promise.all([getCurrentUser(), getGamification()]);
  if (!user) return <GuestProfile />;
  if (!g) throw new Error("Oyun durumu yüklenemedi.");

  const earned = g.badges.filter((b) => b.earned).length;
  const since = new Date(user.createdAt).toLocaleDateString("tr-TR", { month: "long", year: "numeric" });
  const todayPct = Math.min(1, g.today.pagesRead / Math.max(1, g.today.dailyTargetPages));

  const stats = [
    { label: "günlük seri", value: g.streak.current, note: `en uzun: ${g.streak.longest} gün`, Icon: Flame, tone: "#f0476f" },
    { label: "XP bu hafta", value: g.weeklyXp, note: `toplam ${g.totalXp.toLocaleString("tr-TR")} XP`, Icon: Trophy, tone: "#d99a0b" },
    { label: "kitap bitirdin", value: g.stats.booksCompleted, note: `${g.stats.totalPagesRead.toLocaleString("tr-TR")} sayfa okundu`, Icon: Library, tone: "#5b4cf0" },
    { label: "meydan okuma", value: g.stats.quizzesCompleted, note: "tamamlanan tur", Icon: Target, tone: "#ff8a3d" },
  ];

  return (
    <div className={`${container} py-12 sm:py-16`}>
      <div className="bg-hero relative overflow-hidden rounded-[36px] border border-line p-6 sm:p-10">
        <div className="flex flex-wrap items-center gap-6">
          <MyAvatar size={96} className="ring-4 ring-card" />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-bold text-ink-soft">
              Seviye {g.level.current} okur · @{user.username} · {since}&apos;den beri üye
            </p>
            <h1 className="truncate text-4xl font-extrabold tracking-tight sm:text-5xl">
              <MyName />
            </h1>
          </div>
          <Link href="/ayarlar" className={btnSecondary}>
            <Pencil size={16} aria-hidden /> Profili düzenle
          </Link>
        </div>

        <div className="mt-8 max-w-xl">
          <XpBar pct={g.level.progressPct / 100} />
          <p className="mt-2 text-sm font-semibold tabular-nums text-ink-soft">
            Toplam {g.totalXp.toLocaleString("tr-TR")} XP · Seviye {g.level.current + 1} için {g.level.xpToNextLevel.toLocaleString("tr-TR")} XP kaldı
          </p>
        </div>
      </div>

      <ul className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {stats.map(({ label, value, note, Icon, tone }, i) => (
          <Reveal as="li" key={label} delay={i * 0.08}>
            <div className={`${card} flex h-full items-center gap-4 p-5`}>
              <span className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl text-white" style={{ backgroundColor: tone }} aria-hidden>
                <Icon size={22} />
              </span>
              <p>
                <span className="block text-3xl font-extrabold tabular-nums">{value.toLocaleString("tr-TR")}</span>
                <span className="text-sm font-semibold text-ink-soft">{label}</span>
                <span className="block text-xs text-ink-soft">{note}</span>
              </p>
            </div>
          </Reveal>
        ))}
      </ul>

      <section className={`${card} mt-6 p-6`} aria-labelledby="bugun">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h2 id="bugun" className="flex items-center gap-2 text-lg font-extrabold">
              <BookOpen size={20} aria-hidden /> Bugün
            </h2>
            <p className="mt-1 text-sm text-ink-soft">
              {g.today.pagesRead} / {g.today.dailyTargetPages} sayfa ·{" "}
              {g.streak.todayCounted
                ? "bugünkü seri sayıldı"
                : `seri için en az ${g.streak.minPages} sayfa oku`}
              {g.streak.freezeCredits > 0 && (
                <>
                  {" "}· <Snowflake size={13} className="inline align-[-2px]" aria-hidden /> {g.streak.freezeCredits} seri dondurma hakkı
                </>
              )}
            </p>
          </div>
          <Link href="/raflarim" className={btnPrimary}>
            Okuma kaydet
          </Link>
        </div>
        <div className="mt-4 max-w-xl">
          <XpBar pct={todayPct} />
        </div>
      </section>

      <section className="mt-16" aria-labelledby="rozetler">
        <h2 id="rozetler" className="text-2xl font-extrabold tracking-tight sm:text-3xl">
          Rozetler
          <span className="ml-3 rounded-full bg-gold/25 px-3 py-1 align-middle text-base font-bold">
            {earned} / {g.badges.length}
          </span>
        </h2>
        <ul className="mt-8 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
          {g.badges.map((b, i) => (
            <Reveal as="li" key={b.id} delay={Math.min(i, 8) * 0.04}>
              <div className={`${card} group flex h-full flex-col items-start gap-3 p-4`}>
                <span className="transition-transform duration-300 group-hover:-rotate-6 group-hover:scale-110">
                  <BadgeMedal badge={b} size={64} />
                </span>
                <div className="w-full">
                  <p className="font-bold">{b.name}</p>
                  <p className="text-sm leading-5 text-ink-soft">{b.hint}</p>
                  {!b.earned && (
                    <p className="mt-2 text-xs font-semibold tabular-nums text-ink-soft">
                      {b.currentValue.toLocaleString("tr-TR")} / {b.targetValue.toLocaleString("tr-TR")} (%{Math.floor(b.progressPct)})
                    </p>
                  )}
                </div>
              </div>
            </Reveal>
          ))}
        </ul>
      </section>
    </div>
  );
}
