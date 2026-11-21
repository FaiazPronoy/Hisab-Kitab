"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useState } from "react";
import { api } from "@/lib/api";
import { Empty, ErrorNote, Loading, Money, PageTitle, Sheet, inputCls } from "@/components/ui";
import { bnNum, useLang } from "@/lib/i18n";

type Supplier = { key: string; name: string; invoices: number; to_review: number; unpaid: number; totals: Record<string, string>;
  last_invoice_date: string | null; bank_accounts: number; bank_changed: boolean };

export default function Suppliers() {
  const { t, lang } = useLang();
  const [q, setQ] = useState("");
  const list = useQuery({ queryKey: ["suppliers"], queryFn: () => api<Supplier[]>("/suppliers") });
  const rows = (list.data || []).filter((s) => !q || s.name.toLowerCase().includes(q.toLowerCase()));
  const changed = (list.data || []).filter((s) => s.bank_changed).length;

  return (
    <>
      <PageTitle title={t("Suppliers", "সরবরাহকারী")}
        sub={changed ? t(`${changed} ${changed === 1 ? "supplier has" : "suppliers have"} sent new bank details. They are at the top.`, `${bnNum(changed, lang)}টি সরবরাহকারী নতুন ব্যাংক তথ্য পাঠিয়েছে। তারা উপরে আছে।`)
          : t("Invoices, bank accounts and usual amounts for each supplier", "প্রতিটি সরবরাহকারীর ইনভয়েস, ব্যাংক অ্যাকাউন্ট আর সাধারণ পরিমাণ")}
        right={<input type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("Find a supplier", "সরবরাহকারী খুঁজুন")} aria-label={t("Find a supplier", "সরবরাহকারী খুঁজুন")} className={`${inputCls} w-64 max-sm:w-full`} />} />
      {list.isLoading ? <Loading rows={6} /> : list.isError ? <ErrorNote retry={() => list.refetch()}>{t("Could not load the suppliers.", "সরবরাহকারী লোড হয়নি।")}</ErrorNote>
        : !rows.length ? <Sheet><Empty>{q ? t("No supplier has that name.", "এই নামে কোনো সরবরাহকারী নেই।") : t("A supplier gets a file here when its first invoice is read.", "প্রথম ইনভয়েস পড়া হলে সরবরাহকারীর ফাইল এখানে খোলে।")}</Empty></Sheet> : (
        <Sheet tab={t(`${rows.length} ${rows.length === 1 ? "supplier" : "suppliers"} on file`, `${bnNum(rows.length, lang)}টি সরবরাহকারীর ফাইল`)}>
          <div className="overflow-x-auto">
            <table className="tbl min-w-[40rem] text-sm">
              <thead><tr><th>{t("Supplier", "সরবরাহকারী")}</th><th className="r">{t("Invoices", "ইনভয়েস")}</th><th>{t("Waiting", "অপেক্ষায়")}</th><th className="r">{t("Billed in all", "মোট বিল")}</th><th>{t("Bank details", "ব্যাংক তথ্য")}</th><th className="r">{t("Last invoice", "শেষ ইনভয়েস")}</th></tr></thead>
              <tbody>
                {rows.map((s) => (
                  <tr key={s.key}>
                    <td><Link href={`/suppliers/${encodeURIComponent(s.key)}`} className="font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline">{s.name}</Link></td>
                    <td className="r num">{s.invoices}</td>
                    <td className="text-[13px]">
                      {s.to_review ? <span className="font-medium text-review">{t(`${s.to_review} to review`, `${bnNum(s.to_review, lang)}টি রিভিউ`)}</span> : null}
                      {s.to_review && s.unpaid ? ", " : null}
                      {s.unpaid ? <span className="text-ink2">{t(`${s.unpaid} unpaid`, `${bnNum(s.unpaid, lang)}টি অপরিশোধিত`)}</span> : null}
                      {!s.to_review && !s.unpaid ? <span className="text-muted">{t("nothing", "কিছু নেই")}</span> : null}
                    </td>
                    <td className="r">{Object.entries(s.totals).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>)}</td>
                    <td className="text-[13px]">
                      {s.bank_changed ? <span className="font-semibold text-failed">{t("New account to confirm", "নতুন অ্যাকাউন্ট নিশ্চিত করুন")}</span>
                        : s.bank_accounts ? <span className="text-ink2">{t(`${s.bank_accounts} on file`, `${bnNum(s.bank_accounts, lang)}টি জমা`)}</span> : <span className="text-muted">{t("none printed", "ছাপা নেই")}</span>}
                    </td>
                    <td className="r num text-[13px] whitespace-nowrap">{s.last_invoice_date || "-"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Sheet>
      )}
    </>
  );
}
