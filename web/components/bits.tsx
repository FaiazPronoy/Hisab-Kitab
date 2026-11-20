"use client";
import { imageUrl, type Doc, type InvoiceSummary } from "@/lib/api";
import { bnNum, useLang } from "@/lib/i18n";

/** problems on an invoice as plain words in their own ink */
export function Problems({ i }: { i: InvoiceSummary }) {
  const { t, lang } = useLang();
  const bad = (i.findings.critical || 0) + (i.findings.error || 0);
  const warn = i.findings.warning || 0;
  const parts = [];
  if (bad) parts.push(<span key="b" className="text-failed">{t(`${bad} ${bad === 1 ? "error" : "errors"}`, `${bnNum(bad, lang)}টি ত্রুটি`)}</span>);
  if (warn) parts.push(<span key="w" className="text-review">{t(`${warn} to check`, `${bnNum(warn, lang)}টি দেখার`)}</span>);
  if (!parts.length) return <span className="text-muted">{t("no problems listed", "কোনো সমস্যা নেই")}</span>;
  return <span className="flex flex-wrap gap-x-3 text-[13px] font-medium">{parts}</span>;
}

/** where a document came from: an upload, the inbox folder, an email or the demo */
export function Source({ d }: { d: Doc }) {
  const { t } = useLang();
  if (!d.source || d.source === "upload") return <span className="text-muted">{t("upload", "আপলোড")}</span>;
  const label = d.source === "email" ? t("email", "ইমেইল") : d.source === "inbox" ? t("inbox folder", "ইনবক্স ফোল্ডার") : t("demo", "ডেমো");
  return <span className="text-ink2">{label}{d.sender ? <span className="block truncate text-xs text-muted" title={d.sender}>{d.sender}</span> : null}</span>;
}


/** the top of an invoice's first page as a sheet of paper (the real page, not an illustration).
 * zoom enlarges the page so its header reads; boxes are the pen marks around values read from it */
export function PageTop({ docId, page, alt, className, height = 168, zoom = 1, boxes = [] }:
  { docId: string; page: number | null; alt: string; className?: string; height?: number; zoom?: number; boxes?: number[][] }) {
  if (!page) return <div className={`paper rounded-[2px] ${className || ""}`} style={{ height }} aria-hidden />;
  return (
    <div className={`paper overflow-hidden rounded-[2px] bg-white ${className || ""}`} style={{ height }}>
      <div className="relative" style={{ width: `${zoom * 100}%`, marginLeft: `${-(zoom - 1) * 8}%` }}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={imageUrl(docId, page)} alt={alt} loading="lazy" className="block w-full" />
        {boxes.length > 0 && (
          <svg viewBox="0 0 1 1" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
            {boxes.map((b, k) => (
              <rect key={k} className="hk-evidence" x={b[0] - 0.006} y={b[1] - 0.004} width={b[2] - b[0] + 0.012} height={b[3] - b[1] + 0.008}
                fill="rgba(31,79,184,0.08)" stroke="#1f4fb8" vectorEffect="non-scaling-stroke" style={{ strokeWidth: 2 }} />
            ))}
          </svg>
        )}
      </div>
    </div>
  );
}
