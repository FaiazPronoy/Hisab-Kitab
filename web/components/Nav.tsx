"use client";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import Mark from "@/components/Wordmark";
import { useLang } from "@/lib/i18n";
import { isDark, signOut, toggleTheme, type Session } from "@/lib/session";

type Item = { href: string; label: [string, string]; count?: "review" | "overdue" | "mentions"; admin?: boolean };
// what each badge counts, said in words for screen readers and on hover
const COUNT_WORD: Record<string, [string, string]> = { review: ["waiting for review", "রিভিউয়ের অপেক্ষায়"], overdue: ["overdue", "মেয়াদ পেরিয়েছে"] };
const GROUPS: { label: [string, string]; links: Item[] }[] = [
  { label: ["Files", "ফাইল"], links: [
    { href: "/", label: ["Inbox", "ইনবক্স"] },
    { href: "/documents", label: ["Documents", "ডকুমেন্ট"] },
  ] },
  { label: ["Daily work", "রোজকার কাজ"], links: [
    { href: "/review", label: ["To review", "রিভিউ বাকি"], count: "review" },
    { href: "/due", label: ["What is due", "কী বাকি"], count: "overdue" },
    { href: "/payments", label: ["Payment runs", "পেমেন্ট রান"] },
    { href: "/bank", label: ["Bank reconciliation", "ব্যাংক মেলানো"] },
    { href: "/receipts", label: ["Goods received", "মাল প্রাপ্তি"] },
    { href: "/suppliers", label: ["Suppliers", "সরবরাহকারী"] },
    { href: "/search", label: ["Search", "খুঁজুন"] },
    { href: "/reconcile", label: ["Match ledger", "লেজার মেলান"] },
  ] },
  { label: ["Reports", "রিপোর্ট"], links: [
    { href: "/ageing", label: ["Ageing", "বকেয়ার বয়স"] },
    { href: "/ask", label: ["Ask the ledger", "খাতাকে প্রশ্ন"] },
    { href: "/metrics", label: ["Numbers", "পরিসংখ্যান"] },
    { href: "/export", label: ["Export to accounts", "হিসাবে তুলুন"] },
  ] },
  { label: ["Team", "দল"], links: [
    { href: "/people", label: ["People", "লোকজন"], admin: true },
  ] },
];

/** the logo is the name set in type */
export function Wordmark({ className }: { className?: string }) {
  return (
    <Link href="/" className={clsx("block no-underline", className)} aria-label="Hisab Kitab, home">
      <Mark />
    </Link>
  );
}

function Links({ session, onPick }: { session: Session; onPick?: () => void }) {
  const path = usePathname();
  const on = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  const m = useQuery({ queryKey: ["metrics"], queryFn: () => api<any>("/metrics/summary"), refetchInterval: 15000 });
  const counts: Record<string, number | undefined> = { review: m.data?.needs_review, overdue: m.data?.overdue };
  const { t } = useLang();
  return (
    <nav aria-label={t("Main", "প্রধান")}>
      {GROUPS.filter((g) => g.links.some((l) => !l.admin || session.is_admin)).map((g) => (
        <div key={g.label[0]} className="mt-6 first:mt-0">
          <p className="mb-2 pl-3 text-xs text-muted">{t(g.label[0], g.label[1])}</p>
          <ul>
            {g.links.filter((l) => !l.admin || session.is_admin).map((l) => {
              const n = l.count ? counts[l.count] : undefined;
              const active = on(l.href);
              return (
                <li key={l.href}>
                  <Link href={l.href} onClick={onPick} aria-current={active ? "page" : undefined}
                    className={clsx("flex h-9 items-center rounded-l-[4px] pr-4 pl-3 text-[15px] no-underline transition-colors max-lg:h-11 lg:-mr-px",
                      active ? "tab-on font-semibold text-ink" : "text-ink2 hover:bg-folder/60 hover:text-ink")}>
                    {t(l.label[0], l.label[1])}
                    {n && l.count ? (
                      <span className={clsx("num ml-auto text-xs font-semibold", l.count === "review" ? "text-review" : "text-failed")}
                        title={`${n} ${t(COUNT_WORD[l.count][0], COUNT_WORD[l.count][1])}`}>
                        {n}<span className="sr-only"> {t(COUNT_WORD[l.count][0], COUNT_WORD[l.count][1])}</span>
                      </span>
                    ) : null}
                  </Link>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </nav>
  );
}

function Me({ session }: { session: Session }) {
  const { t, lang, setLang } = useLang();
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const read = () => setDark(isDark());
    read();
    window.addEventListener("hk-theme", read);
    return () => window.removeEventListener("hk-theme", read);
  }, []);
  const link = "text-[13px] text-cobalt underline-offset-4 hover:underline max-lg:py-2";
  return (
    <div className="border-t border-rule pt-3">
      <Link href="/account" className="text-sm font-semibold text-ink underline-offset-4 hover:text-cobalt hover:underline">{session.name}</Link>
      <p className="text-xs text-muted">
        {session.role === "approver" ? t("Approver", "অনুমোদনকারী") : t("Clerk", "ক্লার্ক")}
        {session.is_admin ? t(", admin", ", অ্যাডমিন") : ""}
      </p>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
        <button type="button" className={link} onClick={() => setDark(toggleTheme())}>
          {dark ? t("Light theme", "লাইট থিম") : t("Dark theme", "ডার্ক থিম")}
        </button>
        <button type="button" className={link} onClick={() => setLang(lang === "bn" ? "en" : "bn")} lang={lang === "bn" ? "en" : "bn"}>
          {lang === "bn" ? "English" : "বাংলা"}
        </button>
        <button type="button" className={link} onClick={() => signOut()}>{t("Sign out", "সাইন আউট")}</button>
      </div>
    </div>
  );
}

export default function Nav({ session }: { session: Session }) {
  const { t } = useLang();
  const [open, setOpen] = useState(false);
  const path = usePathname();
  useEffect(() => setOpen(false), [path]);
  useEffect(() => {
    document.body.style.overflow = open ? "hidden" : "";
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  return (
    <>
      <aside className="spine fixed inset-y-0 left-0 z-20 hidden w-60 flex-col overflow-y-auto border-r border-rule bg-back py-6 pl-4 lg:flex">
        <Wordmark className="pl-3" />
        <div className="mt-10 flex-1"><Links session={session} /></div>
        <div className="pr-4 pl-3"><Me session={session} /></div>
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-rule bg-back px-4 lg:hidden">
        <Wordmark />
        <button type="button" onClick={() => setOpen(true)} aria-expanded={open}
          className="h-11 rounded-[2px] border border-control px-4 text-sm font-medium text-ink">{t("Menu", "মেনু")}</button>
      </header>

      {open && (
        <div className="fixed inset-0 z-40 flex flex-col overflow-y-auto bg-back px-4 pb-6 lg:hidden" role="dialog" aria-modal="true" aria-label={t("Menu", "মেনু")}>
          <div className="flex h-14 shrink-0 items-center justify-between">
            <Wordmark />
            <button type="button" autoFocus onClick={() => setOpen(false)} className="h-11 rounded-[2px] border border-control px-4 text-sm font-medium text-ink">{t("Close", "বন্ধ")}</button>
          </div>
          <div className="mt-4 flex-1"><Links session={session} onPick={() => setOpen(false)} /></div>
          <div className="mt-6 pl-3"><Me session={session} /></div>
        </div>
      )}
    </>
  );
}
