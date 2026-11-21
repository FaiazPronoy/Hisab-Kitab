"use client";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { api, type Doc } from "@/lib/api";
import { Empty, ErrorNote, Loading, PageTitle, Sheet, Status, linkCls } from "@/components/ui";
import { bnNum, statusLabel, useLang } from "@/lib/i18n";
import { Source } from "@/components/bits";

const STATUSES = ["queued", "processing", "done", "needs_review", "completed_with_errors", "failed"];
const when = (s: string) => new Date(s).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function Documents() {
  const { t, lang } = useLang();
  const [status, setStatus] = useState("");
  const q = useQuery({
    queryKey: ["docs", status],
    queryFn: () => api<{ items: Doc[] }>(`/documents?limit=200${status ? `&status=${status}` : ""}`),
    refetchInterval: 4000,
  });
  const m = useQuery({ queryKey: ["metrics"], queryFn: () => api<any>("/metrics/summary"), refetchInterval: 15000 });
  const counts: Record<string, number> = m.data?.documents || {};
  const all = Object.values(counts).reduce((a, b) => a + b, 0);
  const tabs = [["", t("All", "সব"), all] as const, ...STATUSES.filter((s) => counts[s]).map((s) => [s, statusLabel(s, lang), counts[s]] as const)];
  if (status && !counts[status]) tabs.push([status, statusLabel(status, lang), 0]);
  const items = q.data?.items || [];

  return (
    <>
      <PageTitle title={t("Documents", "ডকুমেন্ট")} sub={t("Newest first", "নতুনগুলো আগে")} />
      {/* status filters are the folder's index tabs; the chosen one joins the sheet below */}
      <div className="-mx-4 overflow-x-auto px-4 sm:mx-0 sm:px-0">
        <div className="relative z-[1] -mb-px flex w-max gap-1" role="tablist" aria-label={t("Filter by status", "অবস্থা দিয়ে বাছুন")}>
          {tabs.map(([v, label, n]) => (
            <button key={v || "all"} type="button" role="tab" aria-selected={status === v} onClick={() => setStatus(v)}
              className={clsx("flex h-9 items-center gap-1.5 rounded-t-[4px] border border-b-0 px-3.5 text-sm first-letter:uppercase max-sm:h-11",
                status === v ? "border-rule bg-sheet font-semibold text-ink" : "border-transparent bg-back/70 text-ink2 hover:bg-back hover:text-ink")}>
              {label}{m.data && <span className="num text-xs text-muted">{bnNum(n, lang)}</span>}
            </button>
          ))}
        </div>
      </div>

      {q.isLoading ? <Loading rows={6} /> : q.isError ? <ErrorNote retry={() => q.refetch()}>{t("Could not load the documents.", "ডকুমেন্ট লোড হয়নি।")} {(q.error as Error).message}</ErrorNote>
        : !items.length ? <Sheet><Empty action={<Link href="/" className={linkCls}>{t("Upload files", "ফাইল আপলোড")}</Link>}>{status ? t("No files with this status.", "এই অবস্থায় কোনো ফাইল নেই।") : t("No files yet.", "এখনো কোনো ফাইল নেই।")}</Empty></Sheet> : (
        <Sheet className="rounded-tl-none">
          <table className="tbl hidden text-sm sm:table">
            <thead><tr><th>{t("File", "ফাইল")}</th><th>{t("Came from", "কোথা থেকে")}</th><th className="r">{t("Pages", "পাতা")}</th><th>{t("Status", "অবস্থা")}</th><th className="r">{t("Arrived", "এসেছে")}</th></tr></thead>
            <tbody>
              {items.map((d) => (
                <tr key={d.id}>
                  <td className="max-w-[26rem]">
                    <Link href={`/documents/${d.id}`} className="block truncate font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline" title={d.filename}>{d.filename}</Link>
                    {d.error_message && <div className="mt-0.5 text-xs text-failed">{d.error_message}</div>}
                  </td>
                  <td className="max-w-[12rem]"><Source d={d} /></td>
                  <td className="r num">{d.pages_done}/{d.page_count}</td>
                  <td><Status value={d.status} /></td>
                  <td className="r whitespace-nowrap text-muted">{when(d.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="sm:hidden">
            {items.map((d) => (
              <li key={d.id} className="border-b border-rule last:border-0">
                <Link href={`/documents/${d.id}`} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-4 py-3 no-underline active:bg-carbon">
                  <span className="truncate font-medium text-ink">{d.filename}</span>
                  <Status value={d.status} />
                  <span className="text-[13px] text-muted"><span className="num">{d.pages_done}/{d.page_count}</span> {t("pages", "পাতা")}, {when(d.created_at)}</span>
                  {d.error_message && <span className="col-span-2 text-xs text-failed">{d.error_message}</span>}
                </Link>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
    </>
  );
}
