"use client";
import { type Doc, type InvoiceSummary } from "@/lib/api";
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

