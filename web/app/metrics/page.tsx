"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { ErrorNote, Loading, PageTitle, Sheet } from "@/components/ui";
import { bnNum, statusLabel, useLang } from "@/lib/i18n";

const DOC_ORDER = ["done", "needs_review", "completed_with_errors", "failed", "rejected", "processing", "finalizing", "queued"];
const INV_ORDER = ["auto_validated", "needs_review", "approved"];
const READ_BY: Record<string, [string, string]> = {
  text_layer: ["Text in the PDF", "PDF-এর লেখা"], ocr: ["OCR (scans)", "OCR (স্ক্যান)"], ocr_heavy: ["OCR, large scans", "OCR, বড় স্ক্যান"],
  vision: ["Image model", "ছবি মডেল"], sheet: ["Spreadsheet", "স্প্রেডশিট"],
};
const pct = (n: number, d: number) => (d ? `${((n / d) * 100).toFixed(1)}%` : "-");

/** one question, one ruled table: what share of things ended where */
function Share({ q, data, order, total }: { q: string; data: Record<string, number>; order: string[]; total: number }) {
  const { t, lang } = useLang();
  const keys = [...order.filter((k) => k in data), ...Object.keys(data).filter((k) => !order.includes(k))];
  return (
    <Sheet title={q}>
      {!keys.length ? <p className="px-4 py-4 text-sm text-ink2">{t("Nothing read yet.", "এখনো কিছু পড়া হয়নি।")}</p> : (
        <table className="tbl text-sm">
          <thead><tr><th>{t("Status", "অবস্থা")}</th><th className="r">{t("Count", "সংখ্যা")}</th><th className="r">{t("Share", "অংশ")}</th></tr></thead>
          <tbody>
            {keys.map((k) => (
              <tr key={k}>
                <td className="first-letter:uppercase">{statusLabel(k, lang)}</td>
                <td className="r num">{bnNum(data[k], lang)}</td>
                <td className="r num text-ink2">{pct(data[k], total)}</td>
              </tr>
            ))}
          </tbody>
          <tfoot><tr><td className="border-t border-ink px-3 py-2 font-semibold">{t("All", "সব")}</td><td className="num border-t border-ink px-3 py-2 text-right font-semibold">{bnNum(total, lang)}</td><td className="border-t border-ink" /></tr></tfoot>
        </table>
      )}
    </Sheet>
  );
}

export default function Metrics() {
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["metrics"], queryFn: () => api<any>("/metrics/summary"), refetchInterval: 10000 });
  const head = <PageTitle title={t("Numbers", "পরিসংখ্যান")} sub={t("Live counts from this system. The measured test results are in EVALUATION.md.", "এই সিস্টেমের এখনকার হিসাব। মাপা পরীক্ষার ফল EVALUATION.md-এ।")} />;
  if (q.isLoading) return <>{head}<Loading rows={3} /></>;
  if (q.isError || !q.data) return <>{head}<ErrorNote retry={() => q.refetch()}>{t("Could not load the numbers.", "পরিসংখ্যান লোড হয়নি।")}</ErrorNote></>;
  const m = q.data;
  const docs: Record<string, number> = m.documents || {};
  const invs: Record<string, number> = m.invoices || {};
  const nDocs = Object.values(docs).reduce((a, b) => a + b, 0);
  const nInv = Object.values(invs).reduce((a, b) => a + b, 0);
  const auto = invs.auto_validated || 0;
  const timing = Object.entries(m.page_timing_ms || {}) as [string, { n: number; p50: number; p95: number }][];

  return (
    <>
      {head}
      <p className="mb-6 max-w-[62ch] text-base text-ink2">
        {t(`${nInv} invoices came in from ${nDocs} files. ${auto} passed every check without a person (${pct(auto, nInv)}); ${m.needs_review} wait for review and ${m.approved_unpaid ?? 0} are approved but not paid.`,
          `${bnNum(nDocs, lang)}টি ফাইল থেকে ${bnNum(nInv, lang)}টি ইনভয়েস এসেছে। ${bnNum(auto, lang)}টি মানুষ ছাড়াই সব যাচাই পাস করেছে (${pct(auto, nInv)}); ${bnNum(m.needs_review, lang)}টি রিভিউর অপেক্ষায় আর ${bnNum(m.approved_unpaid ?? 0, lang)}টি অনুমোদিত কিন্তু পরিশোধ হয়নি।`)}
      </p>
      <div className="grid items-start gap-6 lg:grid-cols-2">
        <Share q={t("Where did the invoices end up?", "ইনভয়েসগুলো কোথায় গেল?")} data={invs} order={INV_ORDER} total={nInv} />
        <Share q={t("Did every file read cleanly?", "সব ফাইল ঠিকমতো পড়া গেছে?")} data={docs} order={DOC_ORDER} total={nDocs} />
      </div>
      <Sheet title={t("How long does one page take?", "এক পাতায় কত সময় লাগে?")} className="mt-6">
        {timing.length === 0 ? <p className="px-4 py-4 text-sm text-ink2">{t("No pages read yet.", "এখনো কোনো পাতা পড়া হয়নি।")}</p> : (
          <div className="overflow-x-auto">
            <table className="tbl text-sm">
              <thead><tr><th>{t("How it was read", "কীভাবে পড়া")}</th><th className="r">{t("Pages", "পাতা")}</th><th className="r">{t("Half took under", "অর্ধেক পাতা এর কম")}</th><th className="r">{t("95 in 100 took under", "১০০টির ৯৫টি এর কম")}</th></tr></thead>
              <tbody>
                {timing.map(([k, v]) => (
                  <tr key={k}>
                    <td>{READ_BY[k] ? t(READ_BY[k][0], READ_BY[k][1]) : k.replaceAll("_", " ")}</td>
                    <td className="r num">{v.n}</td>
                    <td className="r num whitespace-nowrap">{Math.round(v.p50).toLocaleString()} ms</td>
                    <td className="r num whitespace-nowrap">{Math.round(v.p95).toLocaleString()} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Sheet>
      <Sheet title={t("What did the language model cost?", "ভাষা মডেলের খরচ কত?")} className="mt-6">
        <p className="px-4 py-3 text-sm text-ink2">
          {m.llm.calls === 0 ? t("Nothing: the offline rules made no model calls.", "কিছুই না: অফলাইন নিয়মে কোনো মডেল কল হয়নি।")
            : t(`${m.llm.calls} calls, ${Number(m.llm.tokens).toLocaleString()} tokens, about $${Number(m.llm.cost_usd).toFixed(2)} at paid prices.`,
              `${m.llm.calls}টি কল, ${Number(m.llm.tokens).toLocaleString()} টোকেন, পেইড দামে প্রায় $${Number(m.llm.cost_usd).toFixed(2)}।`)}
        </p>
      </Sheet>
    </>
  );
}
