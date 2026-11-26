"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { EmptyTray } from "@/components/Drawings";
import clsx from "clsx";
import Link from "next/link";
import { api, type InvoiceSummary } from "@/lib/api";
import { useState } from "react";
import { Button, Empty, ErrorNote, Loading, Money, PageTitle, Sheet } from "@/components/ui";
import { bnNum, useLang } from "@/lib/i18n";
import { PageTop, Problems } from "@/components/bits";

export default function ReviewQueue() {
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["queue"], queryFn: () => api<InvoiceSummary[]>("/review-queue?limit=200"), refetchInterval: 5000 });
  const rows = q.data || [];
  const qc = useQueryClient();
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<{ approved: string[]; skipped: { id: string; reason: string }[] } | null>(null);
  // only invoices without an error can be approved together; the rest have to be opened
  const clean = (i: InvoiceSummary) => !(i.findings.critical || i.findings.error);
  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const approveChosen = async () => {
    setBusy(true);
    try {
      const r = await api<any>("/invoices/approve-bulk", { method: "POST", body: JSON.stringify({ invoice_ids: [...picked] }) });
      setResult(r);
      setPicked(new Set());
      qc.invalidateQueries({ queryKey: ["queue"] });
      qc.invalidateQueries({ queryKey: ["metrics"] });
    } catch (e: any) {
      setResult({ approved: [], skipped: [{ id: "", reason: e.message }] });
    } finally {
      setBusy(false);
    }
  };
  const name = (id: string) => rows.find((r) => r.id === id)?.supplier_name || id.slice(0, 8);
  return (
    <>
      <PageTitle title={t("To review", "রিভিউ বাকি")}
        sub={t("Worst problems first", "সবচেয়ে গুরুতর সমস্যা আগে")}
        right={rows.length > 0 ? <Link href={`/invoices/${rows[0].id}`} className="inline-flex h-9 items-center rounded-[2px] bg-ink px-3.5 text-sm font-medium text-on-ink no-underline hover:bg-ink2 max-sm:h-11">{t("Open the first one", "প্রথমটা খুলুন")}</Link> : null} />
      {result && (
        <div className="mb-4 rounded-[4px] border border-rule bg-sheet px-4 py-3 text-sm" role="status">
          <p className="font-medium text-passed">{t(`${result.approved.length} approved`, `${bnNum(result.approved.length, lang)}টি অনুমোদিত`)}</p>
          {result.skipped.length > 0 && <ul className="mt-1 text-ink2">{result.skipped.map((x) => <li key={x.id}><span className="font-medium text-ink">{name(x.id)}</span>: {x.reason}</li>)}</ul>}
        </div>
      )}
      {/* the chosen invoices are approved from above the list, never over a row */}
      {picked.size > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-3 rounded-[4px] border border-cobalt/40 bg-sheet px-4 py-3">
          <span className="text-sm font-medium">{t(`${picked.size} chosen`, `${bnNum(picked.size, lang)}টি বাছা`)}</span>
          <Button onClick={approveChosen} pending={busy}>{t("Approve the chosen invoices", "বাছা ইনভয়েস অনুমোদন করুন")}</Button>
          <span className="text-[13px] text-ink2">{t("Each one is checked against your limit and the four-eyes rule.", "প্রতিটি আপনার সীমা আর চার-চোখ নিয়মে যাচাই হয়।")}</span>
        </div>
      )}
      {q.isLoading ? <Loading rows={6} /> : q.isError ? <ErrorNote retry={() => q.refetch()}>{t("Could not load the list.", "তালিকা লোড হয়নি।")}</ErrorNote>
        : !rows.length ? <Sheet><Empty art={<EmptyTray />}>{t("Nothing waits for review. Every invoice passed its checks or was approved.", "রিভিউর অপেক্ষায় কিছু নেই। সব ইনভয়েস যাচাই পাস করেছে বা অনুমোদিত।")}</Empty></Sheet> : (
        <Sheet tab={t(`${rows.length} ${rows.length === 1 ? "invoice" : "invoices"} waiting`, `${bnNum(rows.length, lang)}টি ইনভয়েস অপেক্ষায়`)}>
          <table className="tbl mid hidden text-sm md:table">
            <thead><tr><th className="w-10"><span className="sr-only">{t("Choose", "বাছুন")}</span></th><th className="w-[84px]"><span className="sr-only">{t("Page", "পাতা")}</span></th><th>{t("Supplier", "সরবরাহকারী")}</th><th>{t("Invoice", "ইনভয়েস")}</th><th className="r">{t("Total", "মোট")}</th><th>{t("Problems", "সমস্যা")}</th><th>{t("File", "ফাইল")}</th></tr></thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id}>
                  <td>{clean(i) && <input type="checkbox" checked={picked.has(i.id)} onChange={() => toggle(i.id)} aria-label={t(`Choose ${i.supplier_name}`, `${i.supplier_name} বাছুন`)} />}</td>
                  <td className="!py-1.5"><Link href={`/invoices/${i.id}`} aria-hidden tabIndex={-1} className="block w-[72px]"><PageTop docId={i.document_id} page={i.page_start} height={44} zoom={1.8} alt="" /></Link></td>
                  <td className="align-middle"><Link href={`/invoices/${i.id}`} className="font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline">{i.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</Link></td>
                  <td className="num align-middle text-[13px]">{i.invoice_number || <span className="font-sans text-muted">{t("no number", "নম্বর নেই")}</span>}</td>
                  <td className="r"><Money v={i.total} ccy={i.currency} /></td>
                  <td><Problems i={i} /></td>
                  <td className="max-w-[16rem] truncate text-muted" title={i.filename}>{i.filename}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <ul className="md:hidden">
            {rows.map((i) => (
              <li key={i.id} className="border-b border-rule last:border-0">
                <Link href={`/invoices/${i.id}`} className={clsx("grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 gap-y-1 px-4 py-3 no-underline active:bg-carbon")}>
                  <span className="truncate font-medium text-ink">{i.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</span>
                  <Money v={i.total} ccy={i.currency} className="text-right" />
                  <span className="num truncate text-[13px] text-muted">{i.invoice_number || t("no number", "নম্বর নেই")}</span>
                  <span className="text-right"><Problems i={i} /></span>
                </Link>
              </li>
            ))}
          </ul>
        </Sheet>
      )}
    </>
  );
}
