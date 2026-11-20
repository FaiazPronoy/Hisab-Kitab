"use client";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { Button, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import { isDark, setSession, toggleTheme } from "@/lib/session";

const DEMO = process.env.NEXT_PUBLIC_DEMO_LOGINS !== "0";

// A Mushak 6.3 invoice filed in a manila folder, with the pen box around the line the total was read from.
function Excerpt() {
  const { t } = useLang();
  const rows: [string, string, string][] = [
    ["Corrugated cartons", "500", "4,62,500.00"],
    ["Packing tape", "100", "25,22,498.00"],
    ["Pallet hire", "10", "2,03,763.10"],
  ];
  return (
    <figure className="relative w-full max-w-[30rem] justify-self-center lg:justify-self-end" aria-label={t("Example: a total and the line it was read from", "উদাহরণ: একটি মোট আর যে লাইন থেকে পড়া")}>
      {/* the folder: a back cover with an index tab */}
      <div className="absolute -top-7 left-6 h-8 rounded-t-[4px] border border-b-0 border-rule bg-back px-4 pt-1.5 text-xs text-ink2" aria-hidden>
        {t("Padma Packaging Ltd", "পদ্মা প্যাকেজিং লিমিটেড")}
      </div>
      <div className="rounded-[4px] border border-rule bg-back p-4 pb-0 sm:p-6 sm:pb-0">
        <div className="paper relative -mb-px translate-y-0 rounded-t-[2px] px-5 pt-5 pb-6 text-[12px] text-ink2 sm:rotate-[-0.6deg] sm:px-7">
          <div className="flex items-start justify-between border-b border-ink pb-2">
            <div>
              <p className="text-[15px] font-semibold text-ink">Padma Packaging Ltd</p>
              <p className="num mt-0.5">BIN 0009679290810</p>
            </div>
            <p className="text-right font-semibold text-ink">MUSHAK-6.3<br /><span className="font-normal text-ink2">{t("Tax invoice", "কর চালানপত্র")}</span></p>
          </div>
          <div className="num mt-2 flex justify-between"><span>Challan No CH-2026-58635</span><span>18/02/2026</span></div>
          <table className="num mt-3 w-full">
            <tbody>
              {rows.map(([d, q, a]) => (
                <tr key={d} className="border-b border-rule"><td className="py-1 font-sans">{d}</td><td className="py-1 text-right">{q}</td><td className="py-1 text-right">{a}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="num mt-3 ml-auto grid w-[15rem] max-w-full grid-cols-[1fr_auto] gap-y-1">
            <span>Taxable value</span><span className="text-right">33,27,494.70</span>
            <span>VAT 15%</span><span className="text-right">4,99,124.21</span>
            <span className="relative col-span-2 -mx-2 mt-1 grid grid-cols-[1fr_auto] px-2 py-1 font-semibold text-ink">
              <span>Total payable</span><span className="text-right">38,26,618.91</span>
              <svg className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" aria-hidden>
                <rect className="hk-evidence" x="1" y="1" width="calc(100% - 2px)" height="calc(100% - 2px)" fill="rgba(31,79,184,0.08)" stroke="var(--color-cobalt)" strokeWidth="2" />
              </svg>
            </span>
          </div>
        </div>
      </div>
      <figcaption className="mt-4 grid grid-cols-[6rem_1fr] gap-x-3 gap-y-1 text-[13px]">
        <span className="text-muted">{t("Total", "মোট")}</span><span className="num text-ink">3,826,618.91 BDT</span>
        <span className="text-muted">{t("Read from", "যেখান থেকে")}</span><span className="num text-cobalt">P1:L19, &ldquo;Total payable 38,26,618.91&rdquo;</span>
        <span className="text-muted">{t("Checks", "যাচাই")}</span><span className="text-passed">{t("VAT at 15%, BIN has 13 digits, total adds up", "ভ্যাট ১৫%, BIN ১৩ অঙ্ক, যোগফল মেলে")}</span>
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
            {t("Supplier invoices, checked against their own pages before anyone pays", "সরবরাহকারীর ইনভয়েস, টাকা দেওয়ার আগে নিজের পাতার সাথে মিলিয়ে দেখা")}
          </h1>
          <p className="mt-4 max-w-[46ch] text-base text-ink2">
            {t("Hisab Kitab reads PDFs, scans and spreadsheets from your suppliers. A total, a date or a bank account is kept only when it is printed on the page, and anything doubtful goes to a reviewer before money moves.",
              "হিসাব কিতাব সরবরাহকারীর PDF, স্ক্যান আর স্প্রেডশিট পড়ে। মোট, তারিখ বা ব্যাংক অ্যাকাউন্ট পাতায় ছাপা থাকলেই কেবল রাখা হয়, আর সন্দেহজনক কিছু টাকা যাওয়ার আগে রিভিউয়ারের কাছে যায়।")}
          </p>

          {DEMO && (
            <section className="mt-9" aria-labelledby="demo-h">
              <h2 id="demo-h" className="text-sm font-semibold">{t("Try it as one of two reviewers", "দুজন রিভিউয়ারের একজন হয়ে দেখুন")}</h2>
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
