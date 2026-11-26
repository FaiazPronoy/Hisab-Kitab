"use client";
import Link from "next/link";
import { NoMatch } from "@/components/Drawings";
import { useState, type FormEvent } from "react";
import { Button, Empty, ErrorNote, Money, PageTitle, Sheet, Status, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Row = { id?: string; invoice_number?: string | null; supplier_name: string | null; invoice_date?: string | null; due_date?: string | null;
  paid_at?: string | null; currency: string | null; total: string | null; status?: string; invoices?: number };
type Answer = { path: string; intent: string; slots: Record<string, unknown>; problems: string[]; filter: string | null; count?: number;
  rows: Row[]; grouped?: boolean; totals: Record<string, string>; truncated?: boolean; examples?: string[] };

const INTENT: Record<string, [string, string]> = {
  owed_to_supplier: ["What we owe one supplier", "একজন সরবরাহকারীর পাওনা"], overdue: ["Overdue invoices", "মেয়াদ পেরোনো ইনভয়েস"],
  paid_in_period: ["Paid in a month", "এক মাসে পরিশোধ"], due_soon: ["Due soon", "শিগগির শেষ তারিখ"],
  top_owed: ["Suppliers we owe most", "সবচেয়ে বেশি পাওনা"], waiting_review: ["Waiting for review", "রিভিউয়ের অপেক্ষায়"],
};
const EXAMPLES = ["How much do we owe Bengal Steel?", "Overdue invoices above 1 lakh", "What did we pay in October?", "কোন ইনভয়েস রিভিউয়ের অপেক্ষায়?"];

/** a question becomes one fixed query; the answer is its rows and the filter used, nothing written by a model */
export default function Ask() {
  const { t } = useLang();
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [a, setA] = useState<Answer | null>(null);
  const go = async (question: string) => {
    if (question.trim().length < 2) return;
    setBusy(true);
    setErr(null);
    try {
      setA(await api<Answer>("/ask", { method: "POST", body: JSON.stringify({ question: question.trim() }) }));
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    go(q);
  };
  return (
    <>
      <PageTitle title={t("Ask the ledger", "খাতাকে জিজ্ঞেস করুন")} sub={t("A question picks one of a few fixed reports. You see the rows and the filter that was used.", "প্রশ্ন থেকে কয়েকটি নির্দিষ্ট রিপোর্টের একটি বাছা হয়। সারি আর ব্যবহৃত ফিল্টার দেখানো হয়।")} />
      <form onSubmit={submit} className="mb-6 flex flex-wrap items-end gap-3">
        <label className="min-w-0 flex-1 text-[13px] text-ink2">{t("Your question, in English or Bangla", "আপনার প্রশ্ন, ইংরেজি বা বাংলায়")}
          <input value={q} maxLength={300} onChange={(e) => setQ(e.target.value)} className={`${inputCls} mt-1 block w-full`} placeholder={EXAMPLES[0]} />
        </label>
        <Button type="submit" pending={busy} disabled={q.trim().length < 2}>{t("Ask", "জিজ্ঞেস করুন")}</Button>
      </form>
      <p className="-mt-3 mb-6 flex flex-wrap gap-x-4 gap-y-1 text-[13px] text-ink2">
        {EXAMPLES.map((x) => <button key={x} type="button" className="min-h-6 text-left text-cobalt underline-offset-4 hover:underline" onClick={() => { setQ(x); go(x); }}>{x}</button>)}
      </p>
      {err && <ErrorNote>{err}</ErrorNote>}
      {a && (a.intent === "unknown" ? (
        <Sheet><Empty>{t("That is not one of the questions this page answers. It only reads: it never approves, pays, changes or deletes anything.", "এই প্রশ্নের উত্তর এখানে নেই। এই পাতা শুধু পড়ে: অনুমোদন, পরিশোধ, পরিবর্তন বা মুছে ফেলা করে না।")}
          {a.problems.length > 0 && <span className="mt-1 block text-review">{a.problems.join("; ")}</span>}</Empty></Sheet>
      ) : (
        <Sheet title={t(INTENT[a.intent][0], INTENT[a.intent][1])}>
          <div className="border-b border-rule px-4 py-3 text-[13px] text-ink2">
            <span className="font-medium text-ink">{t("Filter used", "ব্যবহৃত ফিল্টার")}:</span> {a.filter}
            <span className="block text-muted">{t(`Picked by ${a.path}`, `বাছাই: ${a.path}`)}{a.count != null && t(`, ${a.count} invoices`, `, ${a.count}টি ইনভয়েস`)}</span>
            {a.problems.length > 0 && <span className="block text-review">{a.problems.join("; ")}</span>}
          </div>
          {a.rows.length === 0 ? <Empty art={<NoMatch />}>{t("No invoice matches.", "কোনো ইনভয়েস মেলেনি।")}</Empty> : (
            <div className="overflow-x-auto">
              <table className="tbl min-w-[36rem] text-sm">
                {a.grouped ? (
                  <>
                    <thead><tr><th>{t("Supplier", "সরবরাহকারী")}</th><th className="r">{t("Invoices", "ইনভয়েস")}</th><th className="r">{t("Owed", "পাওনা")}</th></tr></thead>
                    <tbody>{a.rows.map((r, k) => <tr key={k}><td>{r.supplier_name}</td><td className="r num">{r.invoices}</td><td className="r"><Money v={r.total} ccy={r.currency} /></td></tr>)}</tbody>
                  </>
                ) : (
                  <>
                    <thead><tr><th>{t("Invoice", "ইনভয়েস")}</th><th>{t("Supplier", "সরবরাহকারী")}</th><th>{a.intent === "paid_in_period" ? t("Paid", "পরিশোধ") : t("Due", "শেষ তারিখ")}</th><th>{t("Status", "অবস্থা")}</th><th className="r">{t("Total", "মোট")}</th></tr></thead>
                    <tbody>{a.rows.map((r) => (
                      <tr key={r.id}>
                        <td><Link href={`/invoices/${r.id}`} className="num">{r.invoice_number || t("no number", "নম্বর নেই")}</Link></td>
                        <td>{r.supplier_name}</td>
                        <td className="num">{(a.intent === "paid_in_period" ? r.paid_at : r.due_date) || "-"}</td>
                        <td>{r.status && <Status value={r.status} />}</td>
                        <td className="r"><Money v={r.total} ccy={r.currency} /></td>
                      </tr>
                    ))}</tbody>
                  </>
                )}
                {Object.keys(a.totals).length > 0 && !a.grouped && (
                  <tfoot><tr className="grand-total font-semibold"><td colSpan={4}>{t("Total", "মোট")}</td><td className="r">{Object.entries(a.totals).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>)}</td></tr></tfoot>
                )}
              </table>
            </div>
          )}
          {a.truncated && <p className="px-4 py-3 text-[13px] text-muted">{t("Showing the first 200.", "প্রথম ২০০টি দেখানো হচ্ছে।")}</p>}
        </Sheet>
      ))}
    </>
  );
}
