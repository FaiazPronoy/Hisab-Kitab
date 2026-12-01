"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AgeingGrid, DueStrip } from "@/components/Charts";
import { InTaka, type BdtTotals } from "@/components/FxRates";
import { Button, ErrorNote, Loading, Money, PageTitle, Sheet, Status, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { bnNum, useLang } from "@/lib/i18n";

type Row = { id: string; supplier_name: string | null; invoice_number: string | null; total: string | null; currency: string | null;
  status: string; due_date: string | null; days: number | null; run: { id: string; name: string } | null;
  duplicate_of?: { id: string; invoice_number: string | null } | null; credit?: boolean; amount_due?: string | null;
  credits_applied?: { id: string; invoice_number: string | null; total: string }[]; applied_to_invoice_id?: string | null;
  due_from_terms?: boolean; discount?: { pct: string; deadline: string; saves: string; days_left: number } | null };
type Group = { invoices: Row[]; count: number; totals: Record<string, string> };
type Payables = { today: string; overdue: Group; this_week: Group; later: Group; no_due_date: Group; credits: Group; awaiting_bank: Group;
  net: Record<string, string>; duplicates_left_out: number; bdt?: Record<string, BdtTotals> };

const GROUPS = [
  { key: "overdue", label: ["Overdue", "মেয়াদ পেরিয়েছে"], ink: "text-failed" },
  { key: "this_week", label: ["Due in the next seven days", "আগামী সাত দিনে শেষ তারিখ"], ink: "text-review" },
  { key: "later", label: ["Due later", "পরে শেষ তারিখ"], ink: "text-ink" },
  { key: "no_due_date", label: ["No due date printed", "শেষ তারিখ ছাপা নেই"], ink: "text-ink2" },
  { key: "awaiting_bank", label: ["Awaiting bank confirmation", "ব্যাংকের নিশ্চয়তার অপেক্ষায়"], ink: "text-cobalt" },
  { key: "credits", label: ["Credit notes", "ক্রেডিট নোট"], ink: "text-ink2" },
] as const;

const plus = (d: number) => {
  const x = new Date();
  x.setDate(x.getDate() + d);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
};

/** where a credit note is set: the invoice it named, or one chosen here from the same supplier's open invoices */
function CreditTarget({ row, all, done }: { row: Row; all: Row[]; done: () => void }) {
  const { t } = useLang();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const target = all.find((x) => x.id === row.applied_to_invoice_id);
  const options = all.filter((x) => !x.credit && !x.duplicate_of && x.supplier_name === row.supplier_name && x.currency === row.currency);
  const set = async (invoiceId: string | null) => {
    setBusy(true);
    setErr(null);
    try {
      await api(`/invoices/${row.id}/credit-target`, { method: "POST", body: JSON.stringify({ invoice_id: invoiceId }) });
      done();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  if (row.applied_to_invoice_id) {
    return (
      <span className="mt-0.5 block text-[13px] text-ink2">{t("set against", "যার বিপরীতে")} <span className="num">{target?.invoice_number || t("a paid invoice", "পরিশোধিত ইনভয়েস")}</span>{" "}
        <button type="button" disabled={busy} className="text-cobalt underline-offset-4 hover:underline disabled:opacity-50" onClick={() => set(null)}>{t("clear", "মুছুন")}</button></span>
    );
  }
  if (!options.length) return <span className="mt-0.5 block text-[13px] text-muted">{t("no open invoice from this supplier to set it against", "এই সরবরাহকারীর খোলা কোনো ইনভয়েস নেই")}</span>;
  return (
    <label className="mt-1 block text-[13px] text-ink2">{t("Set against", "যার বিপরীতে")}{" "}
      <select disabled={busy} defaultValue="" onChange={(e) => e.target.value && set(e.target.value)} className={clsx(inputCls, "h-8 max-sm:h-11")}>
        <option value="">{t("choose an invoice", "ইনভয়েস বাছুন")}</option>
        {options.map((o) => <option key={o.id} value={o.id}>{o.invoice_number}</option>)}
      </select>
      {err && <span className="block text-failed" role="alert">{err}</span>}
    </label>
  );
}

function When({ r }: { r: Row }) {
  const { t, lang } = useLang();
  // a credit note is not paid, so it cannot be late
  if (r.days == null || r.credit) return <span className="text-muted">-</span>;
  const n = Math.abs(r.days);
  if (r.days < 0) return <span className="text-failed">{t(`${n} ${n === 1 ? "day" : "days"} late`, `${bnNum(n, lang)} দিন দেরি`)}</span>;
  if (r.days === 0) return <span className="text-review">{t("today", "আজ")}</span>;
  return <span className="text-ink2">{t(`in ${n} ${n === 1 ? "day" : "days"}`, `${bnNum(n, lang)} দিন পর`)}</span>;
}

export default function Due() {
  const { t, lang } = useLang();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["payables"], queryFn: () => api<Payables>("/payables") });
  const ageing = useQuery({ queryKey: ["ageing", "due-page"], queryFn: () => api<{ currencies: Record<string, { totals: Record<string, string>; total: string }> }>("/reports/ageing") });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [when, setWhen] = useState(plus(2));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const plan = async () => {
    setBusy(true);
    setErr(null);
    try {
      const run = await api<any>("/payment-runs", { method: "POST", body: JSON.stringify({ planned_date: when, invoice_ids: [...picked] }) });
      qc.invalidateQueries({ queryKey: ["payables"] });
      router.push(`/payments?run=${run.id}`);
    } catch (e: any) {
      setErr(e.message);
      setBusy(false);
    }
  };

  const head = <PageTitle title={t("What is due", "কী বাকি")} />;
  if (q.isLoading) return <>{head}<Loading rows={6} /></>;
  if (q.isError || !q.data) return <>{head}<ErrorNote retry={() => q.refetch()}>{t("What is due did not load.", "বাকির তালিকা লোড হয়নি।")}</ErrorNote></>;
  const d = q.data;
  const all = GROUPS.flatMap((g) => d[g.key].invoices);
  // the next 14 days per currency, summed in paisa so no floating point creeps into a figure
  const strip: Record<string, { date: string; amount: number }[]> = {};
  const start = new Date(d.today + "T00:00:00");
  const day = (k: number) => { const x = new Date(start); x.setDate(x.getDate() + k); return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`; };
  const window14 = Array.from({ length: 14 }, (_, k) => day(k));
  for (const r of [...d.this_week.invoices, ...d.later.invoices]) {
    if (r.duplicate_of || r.credit || !r.currency || !r.due_date || !window14.includes(r.due_date)) continue;
    const cents = Math.round(Number(r.amount_due ?? r.total ?? 0) * 100);
    strip[r.currency] ||= window14.map((date) => ({ date, amount: 0 }));
    const cell = strip[r.currency].find((c) => c.date === r.due_date)!;
    cell.amount = (Math.round(cell.amount * 100) + cents) / 100;
  }

  const aged = ageing.data?.currencies || {};
  return (
    <>
      {head}
      {/* the money the team owes, one line per question, before the detail */}
      <Sheet className="mb-6">
        <table className="tbl text-sm">
          <thead><tr><th>{t("When", "কখন")}</th><th className="r">{t("Invoices", "ইনভয়েস")}</th><th className="r">{t("Amount", "টাকা")}</th></tr></thead>
          <tbody>
            {GROUPS.map((g) => (
              <tr key={g.key}>
                <td><a href={`#${g.key}`} className={clsx("font-medium no-underline hover:underline", g.ink)}>{t(g.label[0], g.label[1])}</a></td>
                <td className="r num">{bnNum(d[g.key].count, lang)}</td>
                <td className="r">{Object.keys(d[g.key].totals).length ? <>{Object.entries(d[g.key].totals).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>)}<InTaka b={d.bdt?.[g.key]} /></> : <span className="text-muted">-</span>}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr className="border-t-2 border-double border-ink">
              <td className="font-semibold">{t("Owed after credit notes", "ক্রেডিট নোট বাদে পাওনা")}</td>
              <td />
              <td className="r font-semibold">{Object.keys(d.net || {}).length ? <>{Object.entries(d.net).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>)}<InTaka b={d.bdt?.net} /></> : <span className="text-muted">-</span>}</td>
            </tr>
          </tfoot>
        </table>
        {d.duplicates_left_out > 0 && (
          <p className="border-t border-rule px-3 py-2 text-[13px] text-review">
            {t(`${d.duplicates_left_out} possible ${d.duplicates_left_out === 1 ? "copy" : "copies"} of another invoice left out of these totals`, `${bnNum(d.duplicates_left_out, lang)}টি সম্ভাব্য কপি এই মোটে ধরা হয়নি`)}
          </p>
        )}
      </Sheet>

      {Object.keys(aged).length > 0 && (
        <Sheet className="mb-6" title={t("By days past due", "মেয়াদ পেরোনোর দিন অনুযায়ী")}
          meta={t("invoices with no due date count from their own date", "শেষ তারিখ না থাকলে ইনভয়েসের তারিখ থেকে গোনা")}>
          <AgeingGrid currencies={aged} />
        </Sheet>
      )}
      {Object.keys(strip).length > 0 && (
        <div className="mb-6 grid gap-x-10 gap-y-5 md:grid-cols-2">
          {Object.entries(strip).map(([ccy, days]) => <DueStrip key={ccy} ccy={ccy} days={days} />)}
        </div>
      )}

      {/* the run being planned sits above the lists, never over a row */}
      {picked.size > 0 && (
        <div className="mb-6 flex flex-wrap items-center gap-3 rounded-[4px] border border-cobalt/40 bg-sheet px-4 py-3">
          <span className="text-sm font-medium">{t(`${picked.size} chosen`, `${bnNum(picked.size, lang)}টি বাছা`)}</span>
          <label className="flex items-center gap-2 text-sm text-ink2">{t("Pay on", "পরিশোধের তারিখ")}
            <input type="date" value={when} min={plus(0)} onChange={(e) => setWhen(e.target.value)} className={inputCls} />
          </label>
          <Button onClick={plan} pending={busy}>{t("Plan the payment run", "পেমেন্ট রান পরিকল্পনা করুন")}</Button>
          <button type="button" className="text-sm text-cobalt underline-offset-4 hover:underline" onClick={() => setPicked(new Set())}>{t("Clear", "মুছুন")}</button>
          {err && <p className="w-full text-sm text-failed" role="alert">{err}</p>}
        </div>
      )}
      {all.length === 0 ? <p className="text-sm text-ink2">{t("Nothing is unpaid.", "কিছুই অপরিশোধিত নেই।")}</p> : GROUPS.map((g) => d[g.key].invoices.length > 0 && (
        <Sheet key={g.key} id={g.key} className="mb-8" tab={<span className={g.ink}>{t(g.label[0], g.label[1])}</span>} meta={bnNum(d[g.key].count, lang)}>
          <div className="overflow-x-auto">
            <table className="tbl min-w-[40rem] text-sm">
              <thead><tr><th className="w-10"><span className="sr-only">{t("Choose", "বাছুন")}</span></th><th>{t("Supplier", "সরবরাহকারী")}</th><th>{t("Due", "শেষ তারিখ")}</th><th className="r">{t("Total", "মোট")}</th><th>{t("Status", "অবস্থা")}</th></tr></thead>
              <tbody>
                {d[g.key].invoices.map((r) => {
                  const can = r.status === "approved" && !r.run && !r.duplicate_of && g.key !== "credits" && g.key !== "awaiting_bank";
                  return (
                    <tr key={r.id}>
                      <td>{can && <input type="checkbox" checked={picked.has(r.id)} onChange={() => toggle(r.id)} aria-label={t(`Add ${r.supplier_name} to the run`, `${r.supplier_name} রানে যোগ করুন`)} />}</td>
                      <td>
                        <Link href={`/invoices/${r.id}`} className="font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline">{r.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</Link>
                        <span className="num ml-2 text-xs text-muted">{r.invoice_number}</span>
                        {r.duplicate_of && (
                          <Link href={`/compare?left=${r.id}&right=${r.duplicate_of.id}`} className="mt-0.5 block py-0.5 text-[13px] text-review underline-offset-4 hover:underline">
                            {t("Possible copy of", "সম্ভাব্য কপি:")} <span className="num">{r.duplicate_of.invoice_number || t("another invoice", "অন্য ইনভয়েস")}</span>{t(", not counted", ", মোটে ধরা হয়নি")}
                          </Link>
                        )}
                        {(r.credits_applied || []).map((c) => (
                          <span key={c.id} className="mt-0.5 block text-[13px] text-ink2">{t("less credit note", "বাদ ক্রেডিট নোট")} <span className="num">{c.invoice_number}</span> <Money v={`-${c.total}`} ccy={r.currency} code={false} /></span>
                        ))}
                        {g.key === "credits" && <CreditTarget row={r} all={all} done={() => qc.invalidateQueries({ queryKey: ["payables"] })} />}
                      </td>
                      <td className="whitespace-nowrap"><span className="num text-[13px]">{r.due_date || ""}</span> <span className="text-[13px]"><When r={r} /></span>
                        {r.due_from_terms && <span className="block text-[12px] text-muted">{t("from the printed terms", "ছাপা শর্ত থেকে")}</span>}
                        {r.discount && <span className="block text-[12px] font-medium text-passed">{t(`${r.discount.pct}% off until ${r.discount.deadline}, saves`, `${r.discount.deadline} পর্যন্ত ${r.discount.pct}% ছাড়, বাঁচবে`)} <Money v={r.discount.saves} ccy={r.currency} code={false} /></span>}</td>
                      <td className="r">{r.amount_due ? <><Money v={r.amount_due} ccy={r.currency} /><span className="block text-[12px] text-muted">{t("of", "মোট")} <Money v={r.total} ccy={r.currency} code={false} /></span></>
                        : <Money v={r.total} ccy={r.currency} />}</td>
                      <td>{r.run ? <Link href={`/payments?run=${r.run.id}`} className="text-[13px] text-cobalt underline-offset-4 hover:underline">{t("in", "রানে")} {r.run.name}</Link> : <Status value={r.status} />}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          {d[g.key].count > d[g.key].invoices.length && (
            <p className="border-t border-rule px-4 py-2 text-[13px] text-ink2">{t(`The first ${d[g.key].invoices.length} of ${d[g.key].count}; the totals cover them all. Use Search for the rest.`,
              `${bnNum(d[g.key].count, lang)}টির মধ্যে প্রথম ${bnNum(d[g.key].invoices.length, lang)}টি; মোটে সব ধরা আছে। বাকিগুলো খুঁজুন পাতায়।`)}</p>
          )}
        </Sheet>
      ))}

    </>
  );
}
