"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { Button, inputCls } from "@/components/ui";
import Mark from "@/components/Wordmark";
import FiledInvoice from "@/components/FiledInvoice";
import { useSystem } from "@/components/Demo";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { isDark, setSession, toggleTheme } from "@/lib/session";


function Form() {
  const router = useRouter();
  const { t, lang, setLang } = useLang();
  const next = useSearchParams().get("next") || "/";
  const [user, setUser] = useState("");
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [dark, setDark] = useState(false);
  useEffect(() => setDark(isDark()), []);
  // the server may be asleep on a free host: say so and keep trying instead of failing
  const sys = useSystem();
  const waking = sys.isError || (sys.isLoading && sys.failureCount > 0);
  useEffect(() => {
    if (!sys.isError) return;
    const id = setTimeout(() => sys.refetch(), 5000);
    return () => clearTimeout(id);
  }, [sys.isError, sys.dataUpdatedAt, sys.errorUpdatedAt]); // eslint-disable-line react-hooks/exhaustive-deps
  const DEMO = !!sys.data?.demo_logins;

  const go = async (e: FormEvent | undefined, u = user, p = pw, demoRole?: string) => {
    e?.preventDefault();
    setBusy(u);
    setErr(null);
    try {
      // a demo reviewer signs in by role; no password is in this page
      const r = demoRole
        ? await api<any>("/auth/demo", { method: "POST", body: JSON.stringify({ role: demoRole }) })
        : await api<any>("/auth/login", { method: "POST", body: JSON.stringify({ username: u, password: p }) });
      setSession({ token: r.token, ...r.user, approval_limit: r.approval_limit });
      // only a path on this site: no //host, no backslash that a browser reads as /
      router.replace(next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? next : "/");
    } catch (x: any) {
      setErr(x.message === "Wrong username or password." ? t("Wrong username or password.", "ইউজারনেম বা পাসওয়ার্ড ভুল।") : x.message);
      setBusy(null);
    }
  };

  const people = [
    { u: "nadia", r: "clerk", name: "Nadia Rahman", role: t("Clerk. Fixes values and approves invoices under 10,000.", "ক্লার্ক। মান ঠিক করেন, ১০,০০০-এর কম ইনভয়েস অনুমোদন করেন।") },
    { u: "farhan", r: "approver", name: "Farhan Hossain", role: t("Approver and admin. Approves large invoices and new bank details, pays.", "অনুমোদনকারী ও অ্যাডমিন। বড় ইনভয়েস আর নতুন ব্যাংক তথ্য অনুমোদন করেন, পেমেন্ট দেন।") },
  ];
  const link = "text-[13px] text-cobalt underline-offset-4 hover:underline";

  return (
    <div className="mx-auto flex min-h-screen max-w-[1100px] flex-col px-4 py-6 sm:px-8">
      <header className="flex items-start justify-between">
        <Mark size="lg" />
      </header>

      <div className="my-auto grid items-center gap-x-16 gap-y-12 py-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
        <div className="max-w-[34rem]">
          <h1 className="text-[34px] font-semibold tracking-[-0.025em] sm:text-[40px]">
            {t("Supplier invoices, checked against their own pages before anyone pays", "সরবরাহকারীর ইনভয়েস, টাকা দেওয়ার আগে নিজের পাতার সাথে মিলিয়ে দেখা")}
          </h1>
          <p className="mt-4 max-w-[46ch] text-base text-ink2">
            {t("Hisab Kitab reads PDFs, scans and spreadsheets from your suppliers. A total, a date or a bank account is kept only when it is printed on the page, and anything doubtful goes to a reviewer before money moves.",
              "হিসাব কিতাব সরবরাহকারীর PDF, স্ক্যান আর স্প্রেডশিট পড়ে। মোট, তারিখ বা ব্যাংক অ্যাকাউন্ট পাতায় ছাপা থাকলেই কেবল রাখা হয়, আর সন্দেহজনক কিছু টাকা যাওয়ার আগে রিভিউয়ারের কাছে যায়।")}
          </p>

          {waking && (
            <p className="mt-9 flex items-center gap-2 text-sm text-ink2" role="status">
              <span aria-hidden="true" className="inline-block size-3 animate-spin rounded-full border-2 border-rule border-t-cobalt" />
              {t("Waking up the server. On a free host this can take a minute; this page keeps trying.", "সার্ভার জাগানো হচ্ছে। বিনামূল্যের হোস্টে এক মিনিট লাগতে পারে; এই পাতা চেষ্টা করে যাচ্ছে।")}
            </p>
          )}
          {DEMO && (
            <section className="mt-9" aria-labelledby="demo-h">
              <h2 id="demo-h" className="text-sm font-semibold">{t("Try it as one of two reviewers", "দুজন রিভিউয়ারের একজন হয়ে দেখুন")}</h2>
              <ul className="mt-2 border-y border-rule">
                {people.map((d) => (
                  <li key={d.u} className="border-b border-rule last:border-0">
                    <button type="button" disabled={!!busy} onClick={() => go(undefined, d.u, "", d.r)}
                      className="group flex w-full items-center gap-4 py-3 text-left disabled:opacity-60">
                      <span className="min-w-0 flex-1">
                        <span className="block font-semibold text-ink group-hover:text-cobalt">{d.name}</span>
                        <span className="block text-[13px] text-ink2">{d.role}</span>
                      </span>
                      <span className="text-sm font-medium text-cobalt">{busy === d.u ? t("Signing in", "সাইন ইন হচ্ছে") : t("Sign in", "সাইন ইন")}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <details className="mt-6 group" open={!DEMO}>
            <summary className="cursor-pointer text-sm font-medium text-ink2 hover:text-ink">{t("Sign in with a username", "ইউজারনেম দিয়ে সাইন ইন")}</summary>
            <form onSubmit={go} className="mt-3 grid max-w-sm gap-3">
              <label className="grid gap-1 text-sm text-ink2">{t("Username", "ইউজারনেম")}
                <input value={user} onChange={(e) => setUser(e.target.value)} autoComplete="username" autoCapitalize="none" spellCheck={false} required className={inputCls} />
              </label>
              <label className="grid gap-1 text-sm text-ink2">{t("Password", "পাসওয়ার্ড")}
                <input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required className={inputCls} />
              </label>
              <Button type="submit" pending={busy === user && !!user} disabled={!!busy} className="justify-self-start">{t("Sign in", "সাইন ইন")}</Button>
            </form>
          </details>
          {err && <p className="mt-4 text-sm text-failed" role="alert">{err}</p>}
        </div>

        <FiledInvoice />
      </div>

      <footer className="flex flex-wrap gap-x-5 gap-y-2 border-t border-rule pt-4">
        <button type="button" className={link} onClick={() => setDark(toggleTheme())}>{dark ? t("Light theme", "লাইট থিম") : t("Dark theme", "ডার্ক থিম")}</button>
        <button type="button" className={link} lang={lang === "bn" ? "en" : "bn"} onClick={() => setLang(lang === "bn" ? "en" : "bn")}>{lang === "bn" ? "English" : "বাংলা"}</button>
      </footer>
    </div>
  );
}

export default function Login() {
  return <Suspense><Form /></Suspense>;
}
