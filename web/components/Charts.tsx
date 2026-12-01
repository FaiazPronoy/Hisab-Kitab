"use client";
import { Money } from "@/components/ui";
import { formatMoney } from "@/lib/money";
import { useLang } from "@/lib/i18n";

const BUCKETS = ["current", "1_30", "31_60", "61_90", "over_90"] as const;
const LABEL: Record<string, [string, string]> = {
  current: ["Current", "চলতি"], "1_30": ["1 to 30", "১-৩০"], "31_60": ["31 to 60", "৩১-৬০"], "61_90": ["61 to 90", "৬১-৯০"], over_90: ["Over 90", "৯০+"],
};
// one hue that only gets stronger with age, light enough for ink figures on top in both themes
const TINT: Record<string, number> = { current: 0, "1_30": 8, "31_60": 16, "61_90": 26, over_90: 38 };
const tint = (b: string) => (TINT[b] ? `color-mix(in oklab, var(--color-failed) ${TINT[b]}%, var(--color-sheet))` : undefined);

/** what is owed per currency and by how long it is past due; each row adds up to what is owed after credit notes */
export function AgeingGrid({ currencies }: { currencies: Record<string, { totals: Record<string, string>; total: string }> }) {
  const { t } = useLang();
  const rows = Object.entries(currencies);
  if (!rows.length) return null;
  // a bucket nobody is in takes no room, so the late ones stay in view on a phone
  const shown = BUCKETS.filter((b) => rows.some(([, r]) => Number(r.totals[b] || 0)));
  return (
    <div className="overflow-x-auto">
      <table className="tbl text-sm">
        <thead>
          <tr>
            <th>{t("Currency", "মুদ্রা")}</th>
            {shown.map((b) => <th key={b} className="r">{t(LABEL[b][0], LABEL[b][1])}</th>)}
            <th className="r">{t("Total", "মোট")}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([ccy, r]) => (
            <tr key={ccy}>
              <td className="num font-medium">{ccy}</td>
              {shown.map((b) => {
                const v = Number(r.totals[b] || 0);
                return (
                  <td key={b} className="r" style={v > 0 ? { background: tint(b) } : undefined}>
                    {v ? <Money v={r.totals[b]} ccy={ccy} code={false} /> : <span className="text-muted">-</span>}
                  </td>
                );
              })}
              <td className="r font-semibold"><Money v={r.total} ccy={ccy} code={false} /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** the next fourteen days: one column per day, its height the amount due that day, in one currency */
export function DueStrip({ ccy, days }: { ccy: string; days: { date: string; amount: number }[] }) {
  const { t } = useLang();
  const max = Math.max(...days.map((d) => d.amount), 0);
  if (!max) return null;
  return (
    <figure className="min-w-0">
      <figcaption className="mb-1 text-[13px] text-ink2"><span className="num font-medium text-ink">{ccy}</span> {t("due in the next 14 days", "আগামী ১৪ দিনে")}</figcaption>
      <div className="flex h-16 items-end gap-[3px] border-b border-ink" role="img"
        aria-label={days.filter((d) => d.amount).map((d) => `${d.date}: ${formatMoney(String(d.amount), ccy).text}`).join("; ")}>
        {days.map((d) => (
          <div key={d.date} className="flex-1" title={`${d.date}: ${formatMoney(String(d.amount), ccy).text}`}
            style={{ height: d.amount ? `${Math.max(6, (d.amount / max) * 100)}%` : 0, background: "var(--color-cobalt)" }} />
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-muted"><span className="num">{days[0].date.slice(5)}</span><span className="num">{days[days.length - 1].date.slice(5)}</span></div>
    </figure>
  );
}

type Point = { date: string; total: number; id: string; number: string | null };

/** a supplier's invoice totals over time in one currency, over the band of its usual approved amounts; a dot far above the band stands out */
export function SupplierTotals({ ccy, points, usual }: { ccy: string; points: Point[]; usual: { lowest: string; median: string; highest: string } }) {
  const { t } = useLang();
  const pts = points.filter((p) => p.date && p.total > 0).sort((a, b) => a.date.localeCompare(b.date));
  if (pts.length < 2) return null;
  const lo = Number(usual.lowest), mid = Number(usual.median), hi = Number(usual.highest);
  const top = Math.max(hi, ...pts.map((p) => p.total)) * 1.1;
  const W = 600, H = 160, L = 8, R = 8, T = 10, B = 22;
  const x = (k: number) => L + (k / Math.max(pts.length - 1, 1)) * (W - L - R);
  const y = (v: number) => T + (1 - v / top) * (H - T - B);
  const far = (v: number) => mid > 0 && v > mid * 3; // the same factor the supplier history check uses
  return (
    <figure className="px-4 py-3">
      <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full" role="img"
        aria-label={t(`${pts.length} invoice totals in ${ccy}; usual range ${formatMoney(usual.lowest, ccy).text} to ${formatMoney(usual.highest, ccy).text}`,
          `${ccy}-এ ${pts.length}টি ইনভয়েসের মোট; সাধারণ সীমা ${formatMoney(usual.lowest, ccy).text} থেকে ${formatMoney(usual.highest, ccy).text}`)}>
        <rect x={L} y={y(hi)} width={W - L - R} height={Math.max(y(lo) - y(hi), 1)} fill="var(--color-cobalt-wash)" />
        <line x1={L} x2={W - R} y1={y(mid)} y2={y(mid)} stroke="var(--color-cobalt)" strokeDasharray="4 4" strokeWidth={1} />
        <line x1={L} x2={W - R} y1={H - B} y2={H - B} stroke="var(--color-ink)" strokeWidth={1} />
        {pts.map((p, k) => (
          <circle key={p.id} cx={x(k)} cy={y(p.total)} r={far(p.total) ? 5 : 3.5}
            fill={far(p.total) ? "var(--color-failed)" : "var(--color-ink)"}>
            <title>{`${p.number || ""} ${p.date}: ${formatMoney(String(p.total), ccy).text}`}</title>
          </circle>
        ))}
        <text x={L} y={H - 6} fontSize="11" fill="var(--color-muted)">{pts[0].date}</text>
        <text x={W - R} y={H - 6} fontSize="11" fill="var(--color-muted)" textAnchor="end">{pts[pts.length - 1].date}</text>
      </svg>
      <figcaption className="mt-1 text-[12px] text-ink2">
        {t("Shaded: the usual range of approved invoices; dashed: the middle. A red dot is over three times the middle.",
          "ছায়া: অনুমোদিত ইনভয়েসের সাধারণ সীমা; ড্যাশ: মাঝামাঝি। লাল বিন্দু মাঝামাঝির তিন গুণের বেশি।")}
      </figcaption>
    </figure>
  );
}

/** one bar per line, with the figure beside it; the longest bar is the largest value */
export function Bars({ rows, label }: { rows: { key: string; name: string; n: number; tone?: string }[]; label: string }) {
  const max = Math.max(...rows.map((r) => r.n), 1);
  return (
    <ul className="px-4 py-3" aria-label={label}>
      {rows.map((r) => (
        <li key={r.key} className="grid grid-cols-[minmax(0,11rem)_minmax(0,1fr)_2.5rem] items-center gap-3 py-1 text-[13px] max-sm:grid-cols-[minmax(0,8rem)_minmax(0,1fr)_2rem]">
          <span className="truncate text-ink2" title={r.name}>{r.name}</span>
          <span aria-hidden className="h-3"><span className="block h-full" style={{ width: r.n ? `${Math.max((r.n / max) * 100, 1.5)}%` : 0, background: r.tone || "var(--color-cobalt)" }} /></span>
          <span className="num text-right text-ink">{r.n}</span>
        </li>
      ))}
    </ul>
  );
}

type Week = { week: string; needs_review: number; auto_validated: number; approved: number };
const STACK = [["approved", "var(--color-ink)"], ["auto_validated", "var(--color-passed)"], ["needs_review", "var(--color-review)"]] as const;

/** invoices that arrived in each of the last twelve weeks, split by where they stand now */
export function WeeklyInvoices({ weeks }: { weeks: Week[] }) {
  const { t } = useLang();
  const sum = (w: Week) => w.needs_review + w.auto_validated + w.approved;
  const max = Math.max(...weeks.map(sum), 1);
  return (
    <figure className="px-4 py-4">
      <div className="flex h-32 items-end gap-1.5 border-b border-ink" role="img"
        aria-label={weeks.map((w) => `${w.week}: ${sum(w)}`).join("; ")}>
        {weeks.map((w) => (
          <div key={w.week} className="flex h-full flex-1 flex-col justify-end" title={`${w.week}: ${sum(w)}`}>
            <span className="num text-center text-[11px] text-ink2">{sum(w) || ""}</span>
            {STACK.map(([k, fill]) => <div key={k} style={{ height: `${(w[k] / max) * 82}%`, background: fill }} />)}
          </div>
        ))}
      </div>
      <div className="mt-1 flex justify-between text-[11px] text-muted"><span className="num">{weeks[0]?.week}</span><span className="num">{weeks[weeks.length - 1]?.week}</span></div>
      <figcaption className="mt-1 text-[12px] text-ink2">{t("Counted in the week each invoice arrived; colours as above.", "যে সপ্তাহে ইনভয়েস এসেছে সেই সপ্তাহে গোনা; রং উপরের মতো।")}</figcaption>
    </figure>
  );
}
