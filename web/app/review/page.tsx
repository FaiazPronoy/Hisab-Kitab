"use client";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { api, type InvoiceSummary } from "@/lib/api";
import { Empty, ErrorNote, Loading, Money, PageTitle, Sheet } from "@/components/ui";
import { bnNum, useLang } from "@/lib/i18n";
import { Problems } from "@/components/bits";

export default function ReviewQueue() {
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["queue"], queryFn: () => api<InvoiceSummary[]>("/review-queue?limit=200"), refetchInterval: 5000 });
  const rows = q.data || [];
  return (
    <>
      <PageTitle title={t("To review", "রিভিউ বাকি")}
        sub={t("The most serious problems are at the top.", "সবচেয়ে গুরুতর সমস্যাগুলো উপরে।")}
        right={rows.length > 0 ? <Link href={`/invoices/${rows[0].id}`} className="inline-flex h-9 items-center rounded-[2px] bg-ink px-3.5 text-sm font-medium text-on-ink no-underline hover:bg-ink2 max-sm:h-11">{t("Open the first one", "প্রথমটা খুলুন")}</Link> : null} />
      {q.isLoading ? <Loading rows={6} /> : q.isError ? <ErrorNote retry={() => q.refetch()}>{t("Could not load the list.", "তালিকা লোড হয়নি।")}</ErrorNote>
        : !rows.length ? <Sheet><Empty>{t("Nobody needs to look at anything. Every invoice passed its checks.", "কিছু দেখার দরকার নেই। সব ইনভয়েস যাচাই পাস করেছে।")}</Empty></Sheet> : (
        <Sheet title={t(`${rows.length} ${rows.length === 1 ? "invoice" : "invoices"} waiting`, `${bnNum(rows.length, lang)}টি ইনভয়েস অপেক্ষায়`)}>
          <table className="tbl hidden text-sm md:table">
            <thead><tr><th>{t("Supplier", "সরবরাহকারী")}</th><th>{t("Invoice", "ইনভয়েস")}</th><th className="r">{t("Total", "মোট")}</th><th>{t("Problems", "সমস্যা")}</th><th>{t("File", "ফাইল")}</th></tr></thead>
            <tbody>
              {rows.map((i) => (
                <tr key={i.id}>
                  <td><Link href={`/invoices/${i.id}`} className="font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline">{i.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</Link></td>
                  <td className="num text-[13px]">{i.invoice_number || <span className="font-sans text-muted">{t("no number", "নম্বর নেই")}</span>}</td>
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
