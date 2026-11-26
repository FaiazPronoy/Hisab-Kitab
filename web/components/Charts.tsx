"use client";
import { formatMoney } from "@/lib/money";
import { useLang } from "@/lib/i18n";

const BUCKETS = ["current", "1_30", "31_60", "61_90", "over_90"] as const;
const LABEL: Record<string, [string, string]> = {
  current: ["Current", "চলতি"], "1_30": ["1 to 30", "১-৩০"], "31_60": ["31 to 60", "৩১-৬০"], "61_90": ["61 to 90", "৬১-৯০"], over_90: ["Over 90", "৯০+"],
};
// older debt in a stronger warning tone; current debt stays neutral
const FILL: Record<string, string> = {
  current: "var(--color-rule)", "1_30": "var(--color-review-wash)", "31_60": "var(--color-review)",
  "61_90": "var(--color-failed-wash)", over_90: "var(--color-failed)",
};

/** what is owed in one currency, as one bar split by how long it is past due, with the figures printed on it */
export function AgeingBar({ ccy, totals }: { ccy: string; totals: Record<string, string> }) {
  const { t } = useLang();
  const parts = BUCKETS.map((b) => ({ b, v: Math.max(0, Number(totals[b] || 0)) })).filter((p) => p.v > 0);
  const sum = parts.reduce((a, p) => a + p.v, 0);
  if (!sum) return null;
  let x = 0;
  return (
    <figure className="min-w-0">
      <figcaption className="mb-1 text-[13px] text-ink2"><span className="num font-medium text-ink">{ccy}</span> {t("by days past due", "মেয়াদ পেরোনোর দিন অনুযায়ী")}</figcaption>
      <svg viewBox="0 0 1000 44" preserveAspectRatio="none" className="block h-6 w-full" role="img"
        aria-label={parts.map((p) => `${t(LABEL[p.b][0], LABEL[p.b][1])}: ${formatMoney(String(p.v), ccy).text}`).join("; ")}>
        {parts.map((p) => {
          const w = (p.v / sum) * 1000;
          const r = <rect key={p.b} x={x} y={0} width={Math.max(w - 2, 1)} height={44} fill={FILL[p.b]} />;
          x += w;
          return r;
        })}
      </svg>
      {/* labels sit under the bar in HTML so they never stretch with it */}
      <div className="mt-1 flex text-[12px]">
        {parts.map((p) => (
          <div key={p.b} style={{ width: `${(p.v / sum) * 100}%` }} className="min-w-0 pr-1">
            <span className="block truncate text-ink2" title={t(LABEL[p.b][0], LABEL[p.b][1])}>{t(LABEL[p.b][0], LABEL[p.b][1])}</span>
            <span className="num block truncate text-ink" style={{ color: p.b === "over_90" || p.b === "61_90" ? "var(--color-failed)" : undefined }}>{formatMoney(String(p.v), ccy).text}</span>
          </div>
        ))}
      </div>
    </figure>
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
