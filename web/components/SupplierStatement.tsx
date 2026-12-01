"use client";
import clsx from "clsx";
import { useRef, useState } from "react";
import { Button, Sheet } from "@/components/ui";
import { IfUploads } from "@/components/Demo";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Item = { category: string; severity: string; field: string | null; left_value: string | null; right_value: string | null; delta: string | null;
  left_ref: Record<string, any> | null; right_ref: Record<string, any> | null };

// the order an accountant works through it: what is wrong first, then what agrees
const GROUPS: [string[], [string, string], string][] = [
  [["missing_in_invoices", "missing_in_our_books"], ["On their statement, not in our books", "ওদের স্টেটমেন্টে আছে, আমাদের খাতায় নেই"], "text-failed"],
  [["missing_in_ledger", "payment_not_on_statement", "credit_note_not_on_statement"], ["In our books, not on their statement", "আমাদের খাতায় আছে, ওদের স্টেটমেন্টে নেই"], "text-review"],
  [["amount_mismatch", "payment_amount_mismatch", "credit_note_amount_mismatch", "date_mismatch", "supplier_mismatch", "ambiguous"], ["On both, but different", "দুই জায়গায় আছে, কিন্তু আলাদা"], "text-review"],
  [["matched", "payment_matched", "credit_note_matched", "matched_without_number"], ["Agree", "মিলেছে"], "text-passed"],
];

/** upload a supplier's statement of account and see where it and our books disagree */
export default function SupplierStatement({ supplierKey }: { supplierKey: string }) {
  const { t } = useLang();
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [items, setItems] = useState<Item[] | null>(null);
  const send = async () => {
    const f = file.current?.files?.[0];
    if (!f) return setErr(t("Choose their statement first: CSV, XLSX or the PDF they sent.", "আগে ওদের স্টেটমেন্ট বাছুন: CSV, XLSX বা পাঠানো PDF।"));
    setBusy(true);
    setErr(null);
    try {
      const body = new FormData();
      body.append("file", f);
      const r = await api<{ items: Item[] }>(`/suppliers/${encodeURIComponent(supplierKey)}/statement`, { method: "POST", body });
      setItems(r.items);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  const label = (it: Item) => it.left_value || it.right_value || "-";
  return (
    <Sheet title={t("Check their statement", "ওদের স্টেটমেন্ট মেলান")} className="mt-6">
      <div className="px-4 py-4"><IfUploads><div className="flex flex-wrap items-end gap-3">
        <label className="text-[13px] text-ink2">{t("Statement of account", "হিসাবের বিবরণী")}
          <input ref={file} type="file" accept=".csv,.xlsx,.pdf" className="mt-1 block text-sm text-ink file:mr-3 file:h-9 file:rounded-[2px] file:border file:border-control file:bg-sheet file:px-3 file:text-ink" />
        </label>
        <Button variant="secondary" pending={busy} onClick={send}>{t("Compare with our books", "আমাদের খাতার সাথে মেলান")}</Button>
        {err && <p className="w-full text-sm text-failed" role="alert">{err}</p>}
      </div></IfUploads></div>
      {items && GROUPS.map(([cats, title, ink]) => {
        const rows = items.filter((i) => cats.includes(i.category));
        if (!rows.length) return null;
        return (
          <div key={title[0]} className="border-t border-rule px-4 py-3">
            <p className={clsx("text-sm font-semibold", ink)}>{t(title[0], title[1])} <span className="num font-normal text-muted">{rows.length}</span></p>
            <ul className="mt-1 text-[13px]">
              {rows.map((r, k) => (
                <li key={k} className="py-0.5">
                  <span className="num">{label(r)}</span>
                  {r.field === "total" && r.left_value && r.right_value && r.left_value !== r.right_value && <span className="text-ink2"> {t("ours", "আমাদের")} <span className="num">{r.left_value}</span>, {t("theirs", "ওদের")} <span className="num">{r.right_value}</span></span>}
                  {r.right_ref?.text && <span className="block text-muted">{r.right_ref.text}</span>}
                </li>
              ))}
            </ul>
          </div>
        );
      })}
    </Sheet>
  );
}
