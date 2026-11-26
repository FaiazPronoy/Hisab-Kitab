"use client";
import { useQuery } from "@tanstack/react-query";
import { SettledLedger } from "@/components/Drawings";
import { useState } from "react";
import { Empty, ErrorNote, Loading, Money, PageTitle, Sheet, inputCls, linkCls } from "@/components/ui";
import { api, raw } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Row = { supplier: string; buckets: Record<string, string>; total: string; no_due_date: number };
type Block = { suppliers: Row[]; totals: Record<string, string>; total: string };
type InBdt = { buckets: Record<string, string>; total: string; rate: string; rate_date: string };
type Ageing = { as_of: string; buckets: string[]; currencies: Record<string, Block>;
  bdt?: { currencies: Record<string, InBdt>; totals: Record<string, string>; total: string; missing: string[] } };

const HEAD: Record<string, [string, string]> = {
  current: ["Current", "চলতি"], "1_30": ["1 to 30", "১ থেকে ৩০"], "31_60": ["31 to 60", "৩১ থেকে ৬০"],
  "61_90": ["61 to 90", "৬১ থেকে ৯০"], over_90: ["Over 90", "৯০-এর বেশি"],
};

const today = () => new Date().toISOString().slice(0, 10);

/** an empty bucket is a dash, the way a ledger leaves it */
function Cell({ v, ccy }: { v: string; ccy: string }) {
  return Number(v) === 0 ? <span className="text-muted">-</span> : <Money v={v} ccy={ccy} code={false} />;
}

export default function AgeingPage() {
  const { t } = useLang();
  const [asOf, setAsOf] = useState(today());
  const q = useQuery({ queryKey: ["ageing", asOf], queryFn: () => api<Ageing>(`/reports/ageing?as_of=${asOf}`) });
  const download = async () => {
    const r = await raw(`/reports/ageing.csv?as_of=${asOf}`);
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = `ap-ageing-${asOf}.csv`;
    a.click();
    URL.revokeObjectURL(url);
  };
  const d = q.data;
  return (
    <>
      <PageTitle title={t("Ageing", "বকেয়ার বয়স")} right={
        <div className="flex flex-wrap items-end gap-4">
          <label className="text-[13px] text-ink2">{t("As of", "যে তারিখ পর্যন্ত")}
            <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value || today())} className={`${inputCls} mt-1 block`} />
          </label>
          <button type="button" className={`${linkCls} pb-2 text-sm`} onClick={download}>{t("Download as CSV", "CSV ডাউনলোড")}</button>
        </div>} />
      {q.isLoading ? <Loading rows={6} /> : q.isError || !d ? <ErrorNote retry={() => q.refetch()}>{t("The ageing did not load.", "বকেয়ার হিসাব লোড হয়নি।")}</ErrorNote>
        : Object.keys(d.currencies).length === 0 ? <Sheet><Empty art={<SettledLedger />}>{t("Nothing is owed to any supplier.", "কোনো সরবরাহকারীর কাছে কিছু বাকি নেই।")}</Empty></Sheet>
        : Object.entries(d.currencies).map(([ccy, block]) => (
          <Sheet key={ccy} title={<>{t("Owed in", "বাকি")} <span className="num">{ccy}</span></>} className="mb-6">
            <div className="overflow-x-auto">
              <table className="tbl min-w-[44rem] text-sm">
                <thead><tr><th>{t("Supplier", "সরবরাহকারী")}</th>{d.buckets.map((b) => <th key={b} className="r">{t(HEAD[b][0], HEAD[b][1])}</th>)}<th className="r">{t("Total", "মোট")}</th></tr></thead>
                <tbody>
                  {block.suppliers.map((r) => (
                    <tr key={r.supplier}>
                      <td>{r.supplier}{r.no_due_date > 0 && <span className="block text-[12px] text-muted" title={t("Aged from the invoice date", "ইনভয়েসের তারিখ থেকে হিসাব")}>{t(`${r.no_due_date} without a due date`, `${r.no_due_date}টির শেষ তারিখ নেই`)}</span>}</td>
                      {d.buckets.map((b) => <td key={b} className="r"><Cell v={r.buckets[b]} ccy={ccy} /></td>)}
                      <td className="r font-medium"><Money v={r.total} ccy={ccy} code={false} /></td>
                    </tr>
                  ))}
                </tbody>
                <tfoot>
                  {/* the accountant's rules: a single rule above the total, a double rule under it */}
                  <tr className="grand-total font-semibold">
                    <td>{t("Total", "মোট")}</td>
                    {d.buckets.map((b) => <td key={b} className="r"><Cell v={block.totals[b]} ccy={ccy} /></td>)}
                    <td className="r"><Money v={block.total} ccy={ccy} /></td>
                  </tr>
                  {ccy !== "BDT" && d.bdt?.currencies[ccy] && (
                    <tr className="text-ink2">
                      <td className="text-[12px]">{t("In taka", "টাকায়")} <span className="text-muted">{t("at", "হার")} <span className="num">{d.bdt.currencies[ccy].rate}</span> {t(`per ${ccy}, ${d.bdt.currencies[ccy].rate_date}`, `প্রতি ${ccy}, ${d.bdt.currencies[ccy].rate_date}`)}</span></td>
                      {d.buckets.map((b) => <td key={b} className="r text-[12px]"><Cell v={d.bdt!.currencies[ccy].buckets[b]} ccy="BDT" /></td>)}
                      <td className="r text-[12px]"><Money v={d.bdt.currencies[ccy].total} ccy="BDT" code={false} /></td>
                    </tr>
                  )}
                </tfoot>
              </table>
            </div>
          </Sheet>
        ))}
      {d && Object.keys(d.currencies).some((c) => c !== "BDT") && d.bdt && Object.keys(d.bdt.currencies).length > 0 && (
        <Sheet title={t("Everything owed, in taka", "সব বাকি, টাকায়")} className="mb-6">
          <div className="overflow-x-auto">
            <table className="tbl min-w-[44rem] text-sm">
              <thead><tr><th>{t("Currency", "মুদ্রা")}</th>{d.buckets.map((b) => <th key={b} className="r">{t(HEAD[b][0], HEAD[b][1])}</th>)}<th className="r">{t("Total", "মোট")}</th></tr></thead>
              <tbody>{Object.entries(d.bdt.currencies).map(([ccy, x]) => (
                <tr key={ccy}>
                  <td><span className="num">{ccy}</span>{ccy !== "BDT" && <span className="block text-[12px] text-muted">{t("at", "হার")} <span className="num">{x.rate}</span>, <span className="num">{x.rate_date}</span></span>}</td>
                  {d.buckets.map((b) => <td key={b} className="r"><Cell v={x.buckets[b]} ccy="BDT" /></td>)}
                  <td className="r"><Money v={x.total} ccy="BDT" code={false} /></td>
                </tr>
              ))}</tbody>
              <tfoot>
                <tr className="grand-total font-semibold">
                  <td>{t("Total", "মোট")}</td>
                  {d.buckets.map((b) => <td key={b} className="r"><Cell v={d.bdt!.totals[b]} ccy="BDT" /></td>)}
                  <td className="r"><Money v={d.bdt.total} ccy="BDT" /></td>
                </tr>
              </tfoot>
            </table>
          </div>
          {d.bdt.missing.length > 0 && <p className="px-4 py-3 text-[13px] text-review">{t(`No rate for ${d.bdt.missing.join(", ")}: not in this total. An admin adds rates on People.`, `${d.bdt.missing.join(", ")}-এর হার নেই: এই মোটে নেই। অ্যাডমিন People পাতায় হার যোগ করেন।`)}</p>}
        </Sheet>
      )}
    </>
  );
}
