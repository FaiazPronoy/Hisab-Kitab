"use client";
import { useQuery } from "@tanstack/react-query";
import { SupplierTotals } from "@/components/Charts";
import clsx from "clsx";
import Link from "next/link";
import { use } from "react";
import { api } from "@/lib/api";
import { Empty, ErrorNote, Loading, Money, Note, PageTitle, Sheet, Status, linkCls } from "@/components/ui";
import { fieldLabel, useLang } from "@/lib/i18n";
import SupplierStatement from "@/components/SupplierStatement";
import Withholding from "@/components/Withholding";

type Bank = { account: string; kind: string; first_seen: string; last_seen: string; invoices: number; approved_invoices: number; approved_by: string[];
  status: "approved" | "changed" | "unconfirmed" };

export default function SupplierFile({ params }: { params: Promise<{ key: string }> }) {
  const { key } = use(params);
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["supplier", key], queryFn: () => api<any>(`/suppliers/${encodeURIComponent(decodeURIComponent(key))}`) });
  const back = <Link href="/suppliers" className={clsx(linkCls, "mb-3 inline-block text-sm")}>{t("All suppliers", "সব সরবরাহকারী")}</Link>;
  if (q.isLoading) return <>{back}<Loading rows={6} /></>;
  if (q.isError || !q.data) return <>{back}<ErrorNote retry={() => q.refetch()}>{t("Could not load this supplier.", "সরবরাহকারী লোড হয়নি।")}</ErrorNote></>;
  const s = q.data;
  const banks: Bank[] = s.bank_accounts;
  const changed = banks.filter((b) => b.status === "changed");

  return (
    <>
      {back}
      <PageTitle title={s.name} sub={t(`${s.invoices.length} ${s.invoices.length === 1 ? "invoice" : "invoices"}, billed in ${s.currencies.join(", ") || "no currency"}.`,
        `${s.invoices.length}টি ইনভয়েস, মুদ্রা ${s.currencies.join(", ") || "নেই"}।`)} />
      {changed.length > 0 && <div className="mb-6"><Note tone="warn">{t("This supplier sent bank details that differ from the approved ones. Call the supplier on a number you already know before an approver accepts them.",
        "এই সরবরাহকারী অনুমোদিত তথ্যের থেকে আলাদা ব্যাংক তথ্য পাঠিয়েছে। অনুমোদনের আগে জানা নম্বরে সরবরাহকারীকে ফোন করুন।")}</Note></div>}

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Sheet title={t("Bank details", "ব্যাংক তথ্য")} meta={t("in the order they first appeared", "প্রথম যে ক্রমে এসেছে")}>
          {!banks.length ? <Empty>{t("No invoice from this supplier printed bank details.", "এই সরবরাহকারীর কোনো ইনভয়েসে ব্যাংক তথ্য ছাপা নেই।")}</Empty> : (
            <ol>
              {banks.map((b) => (
                <li key={b.account} className="border-b border-rule px-4 py-3 last:border-0">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
                    <span className="num text-[15px] break-all text-ink">{b.account}</span>
                    <span className={clsx("text-[13px] font-semibold", b.status === "approved" ? "text-passed" : b.status === "changed" ? "text-failed" : "text-review")}>
                      {b.status === "approved" ? t("Approved", "অনুমোদিত") : b.status === "changed" ? t("Changed, not approved", "বদলেছে, অনুমোদিত নয়") : t("Not confirmed yet", "এখনো নিশ্চিত নয়")}
                    </span>
                  </div>
                  <p className="mt-1 text-[13px] text-ink2">
                    {b.kind === "iban" ? "IBAN" : t("Account number", "অ্যাকাউন্ট নম্বর")}.{" "}
                    {t(`Seen on ${b.invoices} ${b.invoices === 1 ? "invoice" : "invoices"} from ${b.first_seen} to ${b.last_seen}`, `${b.first_seen} থেকে ${b.last_seen} পর্যন্ত ${b.invoices}টি ইনভয়েসে`)}
                    {b.approved_by.length ? t(`; approved by ${b.approved_by.join(", ")}.`, `; অনুমোদন করেছেন ${b.approved_by.join(", ")}।`) : "."}
                  </p>
                </li>
              ))}
            </ol>
          )}
        </Sheet>

        <div className="space-y-6">
          <Withholding supplierKey={decodeURIComponent(key)} />
          <Sheet title={t("Usual amounts", "সাধারণ পরিমাণ")} meta={t("approved invoices only", "শুধু অনুমোদিত ইনভয়েস")}>
            {!s.usual_amounts.length ? <Empty>{t("No approved invoice yet, so there is nothing to compare with.", "এখনো কোনো অনুমোদিত ইনভয়েস নেই, তাই তুলনার কিছু নেই।")}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl text-sm">
                <thead><tr><th>{t("Currency", "মুদ্রা")}</th><th className="r">{t("Middle", "মাঝামাঝি")}</th><th className="r">{t("Lowest", "সর্বনিম্ন")}</th><th className="r">{t("Highest", "সর্বোচ্চ")}</th></tr></thead>
                <tbody>{s.usual_amounts.map((u: any) => (
                  <tr key={u.currency}><td className="num">{u.currency} <span className="font-sans text-xs text-muted">({u.invoices})</span></td><td className="r"><Money v={u.median} /></td><td className="r"><Money v={u.lowest} /></td><td className="r"><Money v={u.highest} /></td></tr>
                ))}</tbody>
              </table></div>
            )}
            {s.usual_amounts.length > 0 && (() => {
              const u = s.usual_amounts[0];
              const pts = (s.invoices || []).filter((i: any) => i.currency === u.currency && i.total && !String(i.total).startsWith("-"))
                .map((i: any) => ({ id: i.id, date: i.invoice_date, total: Number(i.total), number: i.invoice_number }));
              return <SupplierTotals ccy={u.currency} points={pts} usual={u} />;
            })()}
          </Sheet>
          <Sheet title={t("How its invoices are laid out", "এর ইনভয়েস কীভাবে সাজানো")}>
            {!s.labels.length && !s.aliases.length ? <Empty>{t("Nothing yet. When a reviewer fixes a value, the label printed before it is remembered here.", "এখনো কিছু নেই। কেউ মান ঠিক করলে তার আগের ছাপা লেবেল এখানে মনে রাখা হয়।")}</Empty> : (
              <ul className="px-4 py-2 text-sm">
                {s.labels.map((l: any) => (
                  <li key={l.field + l.label} className="border-b border-rule py-2 last:border-0">
                    {fieldLabel(l.field, lang)} {t("follows", "আসে")} <span className="num text-cobalt">&ldquo;{l.label}&rdquo;</span>
                    <span className="text-xs text-muted"> {t(`(used ${l.hits} ${l.hits === 1 ? "time" : "times"})`, `(${l.hits} বার)`)}</span>
                  </li>
                ))}
                {s.aliases.map((a: string) => (
                  <li key={a} className="border-b border-rule py-2 last:border-0">{t("Also printed as", "এভাবেও ছাপা হয়")} <span className="num">{a}</span></li>
                ))}
              </ul>
            )}
          </Sheet>
        </div>
      </div>

      <SupplierStatement supplierKey={decodeURIComponent(key)} />
      <Sheet title={t("Invoices", "ইনভয়েস")} className="mt-6">
        <div className="overflow-x-auto">
          <table className="tbl min-w-[40rem] text-sm">
            <thead><tr><th>{t("Number", "নম্বর")}</th><th>{t("Date", "তারিখ")}</th><th>{t("Due", "শেষ তারিখ")}</th><th className="r">{t("Total", "মোট")}</th><th>{t("Pay to", "যেখানে টাকা যাবে")}</th><th>{t("Status", "অবস্থা")}</th></tr></thead>
            <tbody>
              {s.invoices.map((i: any) => (
                <tr key={i.id}>
                  <td><Link href={`/invoices/${i.id}`} className="num text-[13px] text-ink underline-offset-4 hover:text-cobalt hover:underline">{i.invoice_number || t("no number", "নম্বর নেই")}</Link></td>
                  <td className="num text-[13px]">{i.invoice_date || "-"}</td>
                  <td className="num text-[13px]">{i.due_date || "-"}</td>
                  <td className="r"><Money v={i.total} ccy={i.currency} /></td>
                  <td className="num text-[13px] text-ink2">{i.bank_account ? `...${i.bank_account.slice(-4)}` : "-"}</td>
                  <td><Status value={i.paid ? "paid" : i.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Sheet>
    </>
  );
}
