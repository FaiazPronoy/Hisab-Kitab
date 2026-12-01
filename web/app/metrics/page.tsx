"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Bars, WeeklyInvoices } from "@/components/Charts";
import { ErrorNote, Loading, PageTitle, Sheet } from "@/components/ui";
import { bnNum, statusLabel, useLang } from "@/lib/i18n";

const READ_BY: Record<string, [string, string]> = {
  text_layer: ["Text in the PDF", "PDF-এর লেখা"], ocr: ["OCR on a scan", "স্ক্যানে OCR"], ocr_heavy: ["OCR on a large scan", "বড় স্ক্যানে OCR"],
  vision: ["Image model", "ছবি মডেল"], sheet: ["Spreadsheet cells", "স্প্রেডশিটের ঘর"],
};
// each outcome keeps its status ink, so the bar reads like the status words elsewhere
const OUTCOME = [
  { key: "auto_validated", fill: "var(--color-passed)", label: ["Passed every check on its own", "নিজে থেকেই সব যাচাই পাস"] },
  { key: "approved", fill: "var(--color-ink)", label: ["Approved by a reviewer", "রিভিউয়ার অনুমোদন করেছেন"] },
  { key: "needs_review", fill: "var(--color-review)", label: ["Waiting for a reviewer", "রিভিউয়ারের অপেক্ষায়"] },
];
const TOOK: Record<string, [string, string]> = {
  hour: ["Within an hour", "এক ঘণ্টার মধ্যে"], day: ["Within a day", "এক দিনের মধ্যে"], three_days: ["1 to 3 days", "১ থেকে ৩ দিন"],
  week: ["3 to 7 days", "৩ থেকে ৭ দিন"], longer: ["Over a week", "এক সপ্তাহের বেশি"],
};
const pct = (n: number, d: number) => (d ? `${Math.round((n / d) * 100)}%` : "0%");
/** pages are timed in whole milliseconds, so 0 means the step took less than one */
const ms = (v: number, t: (en: string, bn: string) => string) =>
  v < 1 ? t("under 1 ms", "১ ms-এর কম") : `${Math.round(v).toLocaleString()} ms`;

export default function Metrics() {
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["metrics"], queryFn: () => api<any>("/metrics/summary"), refetchInterval: 10000 });
  const head = <PageTitle title={t("Numbers", "পরিসংখ্যান")} />;
  if (q.isLoading) return <>{head}<Loading rows={3} /></>;
  if (q.isError || !q.data) return <>{head}<ErrorNote retry={() => q.refetch()}>{t("The numbers did not load.", "পরিসংখ্যান লোড হয়নি।")}</ErrorNote></>;
  const m = q.data;
  const docs: Record<string, number> = m.documents || {};
  const invs: Record<string, number> = m.invoices || {};
  const nDocs = Object.values(docs).reduce((a, b) => a + b, 0);
  const nInv = OUTCOME.reduce((a, o) => a + (invs[o.key] || 0), 0);
  const failed = (docs.failed || 0) + (docs.rejected || 0) + (docs.completed_with_errors || 0);
  const timing = Object.entries(m.page_timing_ms || {}) as [string, { n: number; p50: number; p95: number }][];

  return (
    <>
      {head}
      <Sheet tab={t("Where every invoice stands", "প্রতিটি ইনভয়েস কোথায় আছে")}>
        <div className="p-6">
        <p className="text-sm text-ink2">
          {t(`${nInv} invoices from ${nDocs} files`, `${bnNum(nDocs, lang)}টি ফাইল থেকে ${bnNum(nInv, lang)}টি ইনভয়েস`)}
          {failed ? t(`, and ${failed} ${failed === 1 ? "file" : "files"} could not be read in full`, `, আর ${bnNum(failed, lang)}টি ফাইল পুরো পড়া যায়নি`) : ""}
        </p>
        {nInv === 0 ? <p className="mt-6 text-sm text-ink2">{t("Nothing has been read yet.", "এখনো কিছু পড়া হয়নি।")}</p> : (
          <>
            <div className="mt-6 flex h-10 w-full overflow-hidden rounded-[2px]" role="img"
              aria-label={OUTCOME.map((o) => `${t(o.label[0], o.label[1])}: ${invs[o.key] || 0}`).join(", ")}>
              {OUTCOME.filter((o) => invs[o.key]).map((o) => (
                <div key={o.key} style={{ width: `${(invs[o.key] / nInv) * 100}%`, background: o.fill }} className="border-r-2 border-sheet last:border-r-0" />
              ))}
            </div>
            <ul className="mt-5 flex flex-wrap gap-x-8 gap-y-2 text-sm">
              {OUTCOME.map((o) => (
                <li key={o.key} className="flex items-baseline gap-2">
                  <span className="inline-block h-2.5 w-2.5 translate-y-px rounded-[2px]" style={{ background: o.fill }} aria-hidden />
                  <span className="text-ink2">{t(o.label[0], o.label[1])}</span>
                  <span className="num text-ink">{bnNum(invs[o.key] || 0, lang)}</span>
                  <span className="num text-muted">{pct(invs[o.key] || 0, nInv)}</span>
                </li>
              ))}
            </ul>
          </>
        )}
        </div>
      </Sheet>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-2">
        {(m.weekly || []).length > 0 && (
          <Sheet title={t("Invoices per week", "সপ্তাহে কত ইনভয়েস")} meta={t("last 12 weeks", "গত ১২ সপ্তাহ")}><WeeklyInvoices weeks={m.weekly} /></Sheet>
        )}
        <Sheet title={t("Time to approve", "অনুমোদনে সময়")} meta={t("from arrival to approval", "আসা থেকে অনুমোদন")}>
          {m.approval_times?.some((x: any) => x.n) ? (
            <Bars label={t("Approved invoices by time taken", "সময় অনুযায়ী অনুমোদিত ইনভয়েস")} rows={m.approval_times.map((x: any) => ({ key: x.key, n: x.n, name: t(TOOK[x.key][0], TOOK[x.key][1]), tone: "var(--color-ink)" }))} />
          ) : <p className="px-4 py-4 text-sm text-ink2">{t("No invoice has been approved yet.", "এখনো কোনো ইনভয়েস অনুমোদিত হয়নি।")}</p>}
        </Sheet>
        <Sheet title={t("Checks that fire most", "যে যাচাই সবচেয়ে বেশি ধরে")} className="lg:col-span-2">
          {m.top_checks?.length ? (
            <Bars label={t("Findings by check", "যাচাই অনুযায়ী সমস্যা")} rows={m.top_checks.map((x: any) => ({ key: x.rule_code, n: x.n, name: x.rule_code,
              tone: x.severity === "error" || x.severity === "critical" ? "var(--color-failed)" : x.severity === "warning" ? "var(--color-review)" : "var(--color-control)" }))} />
          ) : <p className="px-4 py-4 text-sm text-ink2">{t("No check has found a problem.", "কোনো যাচাই সমস্যা পায়নি।")}</p>}
        </Sheet>
      </div>

      <div className="mt-6 grid items-start gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Sheet title={t("Time to read one page", "এক পাতা পড়তে সময়")}>
          {timing.length === 0 ? <p className="px-4 py-4 text-sm text-ink2">{t("No pages read yet.", "এখনো কোনো পাতা পড়া হয়নি।")}</p> : (
            <div className="overflow-x-auto">
              <table className="tbl text-sm">
                <thead><tr><th>{t("Read from", "যেখান থেকে পড়া")}</th><th className="r">{t("Pages", "পাতা")}</th><th className="r">{t("Typical", "সাধারণত")}</th><th className="r">{t("Slowest 5%", "ধীরতম ৫%")}</th></tr></thead>
                <tbody>
                  {timing.map(([k, v]) => (
                    <tr key={k}>
                      <td>{READ_BY[k] ? t(READ_BY[k][0], READ_BY[k][1]) : k.replaceAll("_", " ")}</td>
                      <td className="r num">{v.n}</td>
                      <td className="r num whitespace-nowrap">{ms(v.p50, t)}</td>
                      <td className="r num whitespace-nowrap">{ms(v.p95, t)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Sheet>
        <Sheet title={t("Files by result", "ফলাফল অনুযায়ী ফাইল")}>
          <table className="tbl text-sm">
            <tbody>
              {Object.entries(docs).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                <tr key={k}><td className="first-letter:uppercase">{statusLabel(k, lang)}</td><td className="r num">{bnNum(v, lang)}</td></tr>
              ))}
            </tbody>
          </table>
          <p className="border-t border-rule px-4 py-3 text-[13px] text-ink2">
            {m.llm.calls === 0 || m.llm.cost_usd === 0
              ? t("The language model cost nothing here: the offline rules make no paid calls.", "এখানে ভাষা মডেলের কোনো খরচ হয়নি: অফলাইন নিয়ম কোনো পেইড কল করে না।")
              : t(`Language model: ${m.llm.calls} calls, about $${Number(m.llm.cost_usd).toFixed(2)} at paid prices.`, `ভাষা মডেল: ${m.llm.calls}টি কল, পেইড দামে প্রায় $${Number(m.llm.cost_usd).toFixed(2)}।`)}
          </p>
        </Sheet>
      </div>
    </>
  );
}
