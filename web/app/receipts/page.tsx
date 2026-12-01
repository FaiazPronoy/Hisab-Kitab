"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useRef, useState } from "react";
import { Button, Empty, ErrorNote, Loading, PageTitle, Sheet, inputCls } from "@/components/ui";
import { IfUploads } from "@/components/Demo";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Receipt = { id: number; grn_number: string; po_number: string; supplier_name: string | null; received_on: string | null; source: string;
  lines: { description: string; quantity: string }[] };

function Upload({ kind, label, done }: { kind: "po_lines" | "grns"; label: string; done: (m: string) => void }) {
  const { t } = useLang();
  const file = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const send = async () => {
    const f = file.current?.files?.[0];
    if (!f) return setErr(t("Choose a CSV or XLSX file first.", "আগে একটি CSV বা XLSX ফাইল বাছুন।"));
    setBusy(true);
    setErr(null);
    try {
      const body = new FormData();
      body.append("kind", kind);
      body.append("file", f);
      const r = await api<any>("/procurement/upload", { method: "POST", body });
      done(t(`${r.rows} rows read, ${r.invoices_checked_again} invoices checked again.`, `${r.rows}টি সারি পড়া হয়েছে, ${r.invoices_checked_again}টি ইনভয়েস আবার যাচাই হয়েছে।`));
      if (file.current) file.current.value = "";
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="text-[13px] text-ink2">{label}
        <input ref={file} type="file" accept=".csv,.xlsx" className="mt-1 block text-sm text-ink file:mr-3 file:h-9 file:rounded-[2px] file:border file:border-control file:bg-sheet file:px-3 file:text-ink" />
      </label>
      <Button variant="secondary" pending={busy} onClick={send}>{t("Upload", "আপলোড")}</Button>
      {err && <p className="w-full text-sm text-failed" role="alert">{err}</p>}
    </div>
  );
}

function Enter({ done }: { done: (m: string) => void }) {
  const { t } = useLang();
  const [grn, setGrn] = useState("");
  const [po, setPo] = useState("");
  const [when, setWhen] = useState("");
  const [lines, setLines] = useState([{ description: "", quantity: "" }]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    setBusy(true);
    setErr(null);
    try {
      const body = { grn_number: grn, po_number: po, received_on: when || null,
        lines: lines.filter((l) => l.description.trim() && l.quantity.trim()) };
      const r = await api<any>("/goods-receipts", { method: "POST", body: JSON.stringify(body) });
      done(t(`Receipt ${grn} saved, ${r.invoices_checked_again} invoices checked again.`, `প্রাপ্তি ${grn} সংরক্ষিত, ${r.invoices_checked_again}টি ইনভয়েস আবার যাচাই।`));
      setGrn(""); setPo(""); setWhen(""); setLines([{ description: "", quantity: "" }]);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="text-[13px] text-ink2">{t("Receipt number", "প্রাপ্তি নম্বর")}<input value={grn} onChange={(e) => setGrn(e.target.value)} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
        <label className="text-[13px] text-ink2">{t("Purchase order", "ক্রয় আদেশ")}<input value={po} onChange={(e) => setPo(e.target.value)} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
        <label className="text-[13px] text-ink2">{t("Received on", "পাওয়ার তারিখ")}<input type="date" value={when} onChange={(e) => setWhen(e.target.value)} className={clsx(inputCls, "mt-1 block w-full")} /></label>
      </div>
      {lines.map((l, i) => (
        <div key={i} className="grid grid-cols-[minmax(0,1fr)_7rem] gap-3">
          <input aria-label={t(`Item on line ${i + 1}`, `লাইন ${i + 1}: পণ্য`)} value={l.description} placeholder={t("Item", "পণ্য")}
            onChange={(e) => setLines(lines.map((x, k) => (k === i ? { ...x, description: e.target.value } : x)))} className={inputCls} />
          <input aria-label={t(`Quantity on line ${i + 1}`, `লাইন ${i + 1}: পরিমাণ`)} value={l.quantity} inputMode="decimal" placeholder={t("Qty", "পরিমাণ")}
            onChange={(e) => setLines(lines.map((x, k) => (k === i ? { ...x, quantity: e.target.value } : x)))} className={clsx(inputCls, "num text-right")} />
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" className="text-[13px] text-cobalt underline-offset-4 hover:underline" onClick={() => setLines([...lines, { description: "", quantity: "" }])}>{t("Add a line", "লাইন যোগ")}</button>
        <Button pending={busy} disabled={!grn.trim() || !po.trim()} onClick={save}>{t("Save the receipt", "প্রাপ্তি সংরক্ষণ")}</Button>
        {err && <p className="w-full text-failed" role="alert">{err}</p>}
      </div>
    </div>
  );
}

export default function Receipts() {
  const { t } = useLang();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["goods-receipts"], queryFn: () => api<Receipt[]>("/goods-receipts") });
  const [msg, setMsg] = useState<string | null>(null);
  const done = (m: string) => {
    setMsg(m);
    for (const k of ["goods-receipts", "queue", "metrics", "three-way"]) qc.invalidateQueries({ queryKey: [k] });
  };
  return (
    <>
      <PageTitle title={t("Goods received", "মাল প্রাপ্তি")} />
      <div className="mb-6 grid gap-6 lg:grid-cols-2">
        <Sheet title={t("Enter a receipt", "প্রাপ্তি লিখুন")}><div className="px-5 py-4"><Enter done={done} /></div></Sheet>
        <Sheet title={t("Upload a spreadsheet", "স্প্রেডশিট আপলোড")}>
          <div className="space-y-4 px-5 py-4">
            <IfUploads>
            <Upload kind="grns" label={t("Goods received notes (GRN No, PO Number, Item, Qty Received, Date)", "মাল প্রাপ্তির নোট (GRN No, PO Number, Item, Qty Received, Date)")} done={done} />
            <Upload kind="po_lines" label={t("Purchase order lines (PO Number, Item, Qty, Unit Price)", "ক্রয় আদেশের লাইন (PO Number, Item, Qty, Unit Price)")} done={done} />
            </IfUploads>
          </div>
        </Sheet>
      </div>
      {msg && <p className="mb-6 rounded-[4px] border border-rule bg-carbon px-3 py-2 text-sm text-ink2" role="status">{msg}</p>}
      {q.isLoading ? <Loading rows={4} /> : q.isError ? <ErrorNote retry={() => q.refetch()}>{t("The receipts did not load.", "প্রাপ্তির তালিকা লোড হয়নি।")}</ErrorNote> : (
        <Sheet title={t("Receipts on file", "নথিভুক্ত প্রাপ্তি")}>
          {(q.data || []).length === 0 ? <Empty>{t("No goods received note yet. Enter one above or upload the store's sheet.", "এখনো কোনো প্রাপ্তির নোট নেই। ওপরে লিখুন বা স্টোরের শিট আপলোড করুন।")}</Empty> : (
            <div className="overflow-x-auto"><table className="tbl min-w-[36rem] text-sm">
              <thead><tr><th>{t("Receipt", "প্রাপ্তি")}</th><th>{t("Purchase order", "ক্রয় আদেশ")}</th><th>{t("Received", "তারিখ")}</th><th>{t("Items", "পণ্য")}</th></tr></thead>
              <tbody>{(q.data || []).map((g) => (
                <tr key={g.id}>
                  <td className="num">{g.grn_number}<span className="block font-sans text-[12px] text-muted">{g.source}</span></td>
                  <td className="num">{g.po_number}</td><td className="num text-[13px]">{g.received_on || "-"}</td>
                  <td className="text-[13px]">{g.lines.map((l, k) => <div key={k}><span className="num">{l.quantity}</span> {l.description}</div>)}</td>
                </tr>
              ))}</tbody>
            </table></div>
          )}
        </Sheet>
      )}
    </>
  );
}
