"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";
import { Button, Empty, Money, Sheet, inputCls } from "@/components/ui";
import { api, raw } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Rate = { id: number; currency: string; rate_to_bdt: string; rate_date: string; source: string | null; set_by: string | null };
export type BdtLine = { currency: string; amount: string; bdt: string; rate: string; rate_date: string };
export type BdtTotals = { lines: BdtLine[]; total: string; missing: string[] };

/** one converted figure with the rate and its date printed beside it */
export function Converted({ bdt, rate, date, ccy }: { bdt: string; rate: string; date: string; ccy: string }) {
  const { t } = useLang();
  return (
    <span className="block text-[12px] text-ink2">
      <Money v={bdt} ccy="BDT" code={false} /> <span className="text-muted">{t("at", "হার")} <span className="num">{rate}</span> {t(`per ${ccy}, ${date}`, `প্রতি ${ccy}, ${date}`)}</span>
    </span>
  );
}

/** a block of totals in taka; currencies with no rate are named, never guessed */
export function InTaka({ b }: { b: BdtTotals | undefined }) {
  const { t } = useLang();
  if (!b) return null;
  const foreign = b.lines.filter((l) => l.currency !== "BDT");
  if (!foreign.length && !b.missing.length) return null;
  return (
    <span className="mt-1 block border-t border-rule pt-1">
      {b.lines.map((l) => l.currency === "BDT"
        ? <span key="BDT" className="block text-[12px] text-ink2"><Money v={l.bdt} ccy="BDT" code={false} /> <span className="text-muted">{t("already in taka", "আগে থেকেই টাকায়")}</span></span>
        : <Converted key={l.currency} bdt={l.bdt} rate={l.rate} date={l.rate_date} ccy={l.currency} />)}
      {b.lines.length > 0 && <span className="block text-[12px] font-medium text-ink">{t("In taka", "টাকায়")} <Money v={b.total} ccy="BDT" code={false} /></span>}
      {b.missing.length > 0 && <span className="block text-[12px] text-review">{t(`No rate for ${b.missing.join(", ")}: left out`, `${b.missing.join(", ")}-এর হার নেই: বাদ রাখা হয়েছে`)}</span>}
    </span>
  );
}

/** rates an admin types in; nothing is fetched from outside */
export default function FxRates({ admin }: { admin: boolean }) {
  const { t } = useLang();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["fx-rates"], queryFn: () => api<Rate[]>("/fx-rates") });
  const [f, setF] = useState({ currency: "", rate: "", date: "", source: "" });
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    setMsg(null);
    try {
      await fn();
      setMsg({ text: ok });
      if (key === "add") setF({ currency: "", rate: "", date: "", source: "" });
      ["fx-rates", "payables", "ageing"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    } finally {
      setBusy(null);
    }
  };
  const add = () => run("add", () => api("/fx-rates", { method: "POST", body: JSON.stringify({
    currency: f.currency, rate_to_bdt: f.rate, rate_date: f.date, source: f.source || null }) }), t("Rate saved.", "হার সংরক্ষিত।"));
  const rows = q.data || [];
  return (
    <Sheet title={t("Exchange rates to taka", "টাকায় বিনিময় হার")} className="mt-6">
      <p className="px-4 pt-3 text-[13px] text-ink2">{t("Typed in by an admin. What is due and the ageing use the newest rate on or before the day.", "অ্যাডমিন লিখে দেন। কী বাকি আর বকেয়ার বয়স সেই দিনের বা তার আগের সর্বশেষ হার ব্যবহার করে।")}</p>
      {rows.length === 0 ? <Empty>{t("No rate yet: amounts stay in their own currency.", "এখনো কোনো হার নেই: অঙ্ক নিজের মুদ্রায় থাকবে।")}</Empty> : (
        <div className="overflow-x-auto"><table className="tbl min-w-[32rem] text-sm">
          <thead><tr><th>{t("Currency", "মুদ্রা")}</th><th className="r">{t("Taka for one", "এক এককে টাকা")}</th><th>{t("Date", "তারিখ")}</th><th>{t("Source", "উৎস")}</th>{admin && <th><span className="sr-only">{t("Remove", "সরান")}</span></th>}</tr></thead>
          <tbody>{rows.map((r) => (
            <tr key={r.id}>
              <td className="num">{r.currency}</td><td className="r num">{r.rate_to_bdt}</td><td className="num">{r.rate_date}</td>
              <td className="text-ink2">{r.source || "-"}</td>
              {admin && <td className="r"><Button variant="quiet" pending={busy === `drop${r.id}`} disabled={!!busy}
                onClick={() => run(`drop${r.id}`, () => raw(`/fx-rates/${r.id}`, { method: "DELETE" }), t("Rate removed.", "হার সরানো হয়েছে।"))}>{t("Remove", "সরান")}</Button></td>}
            </tr>
          ))}</tbody>
        </table></div>
      )}
      {admin && (
        <div className="grid gap-3 border-t border-rule px-4 py-4 text-[13px] sm:grid-cols-4">
          <label className="text-ink2">{t("Currency", "মুদ্রা")}<input value={f.currency} placeholder="USD" onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase().slice(0, 3) })} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
          <label className="text-ink2">{t("Taka for one unit", "এক এককে টাকা")}<input value={f.rate} inputMode="decimal" onChange={(e) => setF({ ...f, rate: e.target.value })} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
          <label className="text-ink2">{t("Rate date", "হারের তারিখ")}<input type="date" value={f.date} onChange={(e) => setF({ ...f, date: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")} /></label>
          <label className="text-ink2">{t("Source (optional)", "উৎস (ঐচ্ছিক)")}<input value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")} /></label>
          <div className="flex flex-wrap items-center gap-3 sm:col-span-4">
            <Button variant="secondary" pending={busy === "add"} disabled={f.currency.length !== 3 || !f.rate || !f.date || !!busy} onClick={add}>{t("Add the rate", "হার যোগ")}</Button>
            {msg && <span className={clsx(msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</span>}
          </div>
        </div>
      )}
    </Sheet>
  );
}
