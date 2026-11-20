"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { Button, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { isDark, setSession, toggleTheme } from "@/lib/session";

const DEMO = process.env.NEXT_PUBLIC_DEMO_LOGINS !== "0";

// A torn-off corner of a real invoice: the line the total was read from, with the pen box around it.
function Excerpt() {
  const { t } = useLang();
  return (
    <figure className="w-full max-w-[26rem]" aria-label={t("Example: a value and the line it was read from", "উদাহরণ: একটি মান আর যে লাইন থেকে পড়া")}>
      <div className="rounded-[4px] border border-rule bg-sheet px-5 pt-4 pb-5 text-[13px] text-ink2">
        <div className="flex justify-between border-b border-rule pb-2 font-semibold text-ink"><span>Padma Packaging Ltd</span><span>MUSHAK-6.3</span></div>
        <div className="num mt-3 grid grid-cols-[1fr_auto] gap-y-1.5">
          <span>Taxable value</span><span className="text-right">33,27,494.70</span>
          <span>VAT 15%</span><span className="text-right">4,99,124.21</span>
          <span className="relative col-span-2 -mx-1.5 grid grid-cols-[1fr_auto] px-1.5 py-0.5 font-semibold text-ink outline-2 outline-cobalt outline-offset-0 [outline-style:solid]">
            <span>Total payable</span><span className="text-right">38,26,618.91</span>
          </span>
        </div>
      </div>
      <figcaption className="mt-3 grid grid-cols-[7rem_1fr] gap-x-3 gap-y-1 text-[13px]">
        <span className="text-muted">{t("Total", "মোট")}</span><span className="num text-ink">3826618.91 BDT</span>
        <span className="text-muted">{t("Read from", "যেখান থেকে")}</span><span className="num text-cobalt">P1:L19 &ldquo;Total payable 38,26,618.91&rdquo;</span>
      </figcaption>
    </figure>
  );
}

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

  const go = async (e: FormEvent | undefined, u = user, p = pw) => {
    e?.preventDefault();
    setBusy(u);
    setErr(null);
    try {
      const r = await api<any>("/auth/login", { method: "POST", body: JSON.stringify({ username: u, password: p }) });
      setSession({ token: r.token, ...r.user, approval_limit: r.approval_limit });
      // only a path on this site: no //host, no backslash that a browser reads as /
      router.replace(next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? next : "/");
    } catch (x: any) {
      setErr(x.message === "Wrong username or password." ? t("Wrong username or password.", "ইউজারনেম বা পাসওয়ার্ড ভুল।") : x.message);
      setBusy(null);
    }
  };

  const people = [
    { u: "nadia", p: "demo-clerk", name: "Nadia Rahman", role: t("Clerk. Fixes values and approves invoices under 10,000.", "ক্লার্ক। মান ঠিক করেন, ১০,০০০-এর কম ইনভয়েস অনুমোদন করেন।") },
    { u: "farhan", p: "demo-approver", name: "Farhan Hossain", role: t("Approver and admin. Approves large invoices and new bank details, pays.", "অনুমোদনকারী ও অ্যাডমিন। বড় ইনভয়েস আর নতুন ব্যাংক তথ্য অনুমোদন করেন, পেমেন্ট দেন।") },
  ];
  const link = "text-[13px] text-cobalt underline-offset-4 hover:underline";

  return (
    <div className="mx-auto flex min-h-screen max-w-[1100px] flex-col px-4 py-6 sm:px-8">
      <header className="flex items-start justify-between">
        <div className="leading-none">
          <span className="block text-[22px] font-bold tracking-[-0.02em]">Hisab Kitab</span>
          <span lang="bn" className="mt-1 block font-bangla text-sm text-muted">হিসাব কিতাব</span>
        </div>
      </header>

      <div className="my-auto grid items-center gap-x-16 gap-y-12 py-12 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]">
        <div className="max-w-[34rem]">
          <h1 className="text-[34px] font-semibold tracking-[-0.025em] sm:text-[40px]">
            {t("Accounts payable that shows where every number came from.", "প্রতিটি সংখ্যা কোথা থেকে এল, তা দেখায় এমন হিসাব বিভাগ।")}
          </h1>
          <p className="mt-4 max-w-[46ch] text-base text-ink2">
            {t("It reads supplier invoices, keeps a value only if it is printed on the page, sends doubtful ones to the right person, and pays what is approved.",
              "সরবরাহকারীর ইনভয়েস পড়ে, পাতায় ছাপা থাকলেই কেবল মান রাখে, সন্দেহজনকগুলো ঠিক মানুষের কাছে পাঠায়, আর অনুমোদিতগুলোর পেমেন্ট দেয়।")}
          </p>

          {DEMO && (
            <section className="mt-9" aria-labelledby="demo-h">
              <h2 id="demo-h" className="text-sm font-semibold">{t("Sign in as a demo person", "ডেমো ব্যক্তি হিসেবে সাইন ইন")}</h2>
              <ul className="mt-2 border-y border-rule">
                {people.map((d) => (
                  <li key={d.u} className="border-b border-rule last:border-0">
                    <button type="button" disabled={!!busy} onClick={() => go(undefined, d.u, d.p)}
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

        <Excerpt />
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
