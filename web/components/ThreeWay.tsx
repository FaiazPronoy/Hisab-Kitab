"use client";
import { useQuery } from "@tanstack/react-query";
import clsx from "clsx";
import { Money, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Side = { description: string | null; quantity: string | null; unit_price: string | null } | null;
type Row = { invoice: Side; po: Side; received: string | null; billed_all_invoices: string | null };
type View = { available: boolean; po_number?: string; receipts?: { grn_number: string; received_on: string | null }[]; rows?: Row[] };

/** the invoice, its purchase order and the goods received, line by line; a figure the others do not back is marked */
export default function ThreeWay({ invoiceId, currency }: { invoiceId: string; currency: string | null }) {
  const { t } = useLang();
  const q = useQuery({ queryKey: ["three-way", invoiceId], queryFn: () => api<View>(`/invoices/${invoiceId}/three-way`) });
  const v = q.data;
  if (!v?.available || !v.rows) return null;
  const n = (x: string | null | undefined) => (x == null ? null : Number(x));
  return (
    <Sheet title={t("Order and receipt", "অর্ডার ও প্রাপ্তি")} meta={<span className="num">{v.po_number}</span>}>
      <div className="overflow-x-auto">
        <table className="tbl min-w-[26rem] text-[13px]">
          <thead><tr><th>{t("Item", "পণ্য")}</th><th className="r">{t("Billed", "বিলে")}</th><th className="r">{t("Ordered", "অর্ডারে")}</th><th className="r">{t("Received", "পাওয়া গেছে")}</th></tr></thead>
          <tbody>
            {v.rows.map((r, i) => {
              const priceHigh = r.po && r.invoice?.unit_price != null && r.po.unit_price != null && Number(r.invoice.unit_price) > Number(r.po.unit_price);
              const short = r.received != null && r.billed_all_invoices != null && Number(r.billed_all_invoices) > Number(r.received);
              return (
                <tr key={i} className={clsx((priceHigh || short) && "[&>td]:bg-failed-wash")}>
                  <td>{r.invoice?.description || "-"}{!r.po && <span className="block text-muted">{t("not on the purchase order", "অর্ডারে নেই")}</span>}</td>
                  <td className="r"><span className="num">{r.invoice?.quantity ?? "-"}</span> x <Money v={r.invoice?.unit_price} ccy={currency} code={false} className={clsx(priceHigh && "text-failed")} /></td>
                  <td className="r">{r.po ? <><span className="num">{r.po.quantity}</span> x <Money v={r.po.unit_price} ccy={currency} code={false} /></> : "-"}</td>
                  <td className={clsx("r num", short && "font-semibold text-failed")}>{r.received ?? <span className="font-sans text-muted">{t("no receipt", "প্রাপ্তি নেই")}</span>}
                    {short && n(r.billed_all_invoices) != null && <span className="block font-sans text-[12px]">{t(`${r.billed_all_invoices} billed in all`, `মোট ${r.billed_all_invoices} বিল`)}</span>}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="border-t border-rule px-4 py-2 text-[13px] text-ink2">
        {v.receipts && v.receipts.length ? t(`Receipts: ${v.receipts.map((g) => g.grn_number).join(", ")}`, `প্রাপ্তি: ${v.receipts.map((g) => g.grn_number).join(", ")}`)
          : t("No goods received note for this purchase order yet.", "এই অর্ডারের কোনো মাল প্রাপ্তির নোট এখনো নেই।")}
      </p>
    </Sheet>
  );
}
