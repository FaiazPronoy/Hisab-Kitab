"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { useSession } from "@/components/Shell";
import { Button, Empty, ErrorNote, Loading, Money, Note, PageTitle, Sheet, Status, linkCls } from "@/components/ui";
import { api, raw } from "@/lib/api";
import { bnNum, useLang } from "@/lib/i18n";

type Run = { id: string; name: string; planned_date: string; status: "draft" | "file_made" | "paid"; created_by: string;
  batch_id: string | null; paid_by: string | null; paid_at: string | null; invoice_count: number; totals: Record<string, string>;
  invoices?: { id: string; supplier_name: string | null; invoice_number: string | null; total: string | null; currency: string | null; due_date: string | null; bank_account: string | null }[] };

async function download(batchId: string) {
  const r = await raw(`/payments/batches/${batchId}/file`);
  const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "")?.[1] || "payments";
  const url = URL.createObjectURL(await r.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

// the three stages of a run, as the steps a person really takes
function Steps({ status }: { status: Run["status"] }) {
  const { t } = useLang();
  const at = { draft: 0, file_made: 1, paid: 2 }[status];
  const steps = [t("Planned", "পরিকল্পিত"), t("Bank file made", "ব্যাংক ফাইল তৈরি"), t("Paid", "পরিশোধিত")];
  return (
    <ol className="flex flex-wrap gap-x-6 gap-y-1 text-[13px]">
      {steps.map((s, k) => (
        <li key={s} className={clsx("border-t-2 pt-1", k <= at ? "border-ink font-semibold text-ink" : "border-rule text-muted")}>{s}</li>
      ))}
    </ol>
  );
}

function RunSheet({ run, approver }: { run: Run; approver: boolean }) {
  const { t, lang } = useLang();
  const qc = useQueryClient();
  const detail = useQuery({ queryKey: ["run", run.id], queryFn: () => api<Run>(`/payment-runs/${run.id}`) });
  const [busy, setBusy] = useState<string | null>(null);
  const [fmt, setFmt] = useState("pain001");
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const r = detail.data || run;
  const act = async (name: string, path: string, init: RequestInit, then?: (x: any) => Promise<void> | void) => {
    setBusy(name);
    setMsg(null);
    try {
      const x = await api<any>(path, init);
      await then?.(x);
      qc.invalidateQueries({ queryKey: ["runs"] });
      qc.invalidateQueries({ queryKey: ["run", run.id] });
      qc.invalidateQueries({ queryKey: ["payables"] });
      qc.invalidateQueries({ queryKey: ["metrics"] });
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    } finally {
      setBusy(null);
    }
  };
  return (
    <Sheet id={run.id} className="mb-6">
      <div className="flex flex-wrap items-start justify-between gap-4 border-b border-rule px-5 py-4">
        <div>
          <h2 className="text-lg font-semibold">{r.name}</h2>
          <p className="mt-0.5 text-sm text-ink2">
            {t(`Pay on ${r.planned_date}, ${r.invoice_count} ${r.invoice_count === 1 ? "invoice" : "invoices"}, planned by ${r.created_by}`,
              `${r.planned_date} তারিখে পরিশোধ, ${bnNum(r.invoice_count, lang)}টি ইনভয়েস, পরিকল্পনা করেছেন ${r.created_by}`)}
            {r.paid_by ? t(`, paid by ${r.paid_by}`, `, পরিশোধ করেছেন ${r.paid_by}`) : ""}
          </p>
        </div>
        <div className="text-right">{Object.entries(r.totals).map(([c, v]) => <div key={c}><Money v={v} ccy={c} className="text-lg" /></div>)}</div>
        <div className="basis-full"><Steps status={r.status} /></div>
      </div>
      {r.invoices && (
        <div className="overflow-x-auto">
          <table className="tbl min-w-[36rem] text-sm">
            <thead><tr><th>{t("Supplier", "সরবরাহকারী")}</th><th>{t("Due", "শেষ তারিখ")}</th><th>{t("Pay to", "যেখানে টাকা যাবে")}</th><th className="r">{t("Amount", "টাকা")}</th>
              {r.status === "draft" && <th className="w-24"><span className="sr-only">{t("Remove", "সরান")}</span></th>}</tr></thead>
            <tbody>
              {r.invoices.map((i) => (
                <tr key={i.id}>
                  <td><Link href={`/invoices/${i.id}`} className="font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline">{i.supplier_name}</Link> <span className="num text-xs text-muted">{i.invoice_number}</span></td>
                  <td className="num text-[13px]">{i.due_date || "-"}</td>
                  <td className="num text-[13px] text-ink2">{i.bank_account ? `...${i.bank_account.slice(-4)}` : <span className="font-sans text-failed">{t("no account printed", "অ্যাকাউন্ট ছাপা নেই")}</span>}</td>
                  <td className="r"><Money v={i.total} ccy={i.currency} /></td>
                  {r.status === "draft" && <td className="r"><button type="button" disabled={!!busy} className="text-[13px] text-cobalt underline-offset-4 hover:underline disabled:opacity-50"
                    onClick={() => act("remove", `/payment-runs/${r.id}`, { method: "PATCH", body: JSON.stringify({ remove: [i.id] }) })}>{t("Take out", "বাদ দিন")}</button></td>}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-3 border-t border-rule px-5 py-3">
        {r.status === "draft" && (approver ? (
          <>
            <label className="flex items-center gap-2 text-sm text-ink2">{t("Bank file", "ব্যাংক ফাইল")}
              <select value={fmt} onChange={(e) => setFmt(e.target.value)} className="h-9 rounded-[2px] border border-control bg-sheet px-2 text-sm text-ink max-sm:h-11">
                <option value="pain001">{t("ISO 20022 pain.001 (XML)", "ISO 20022 pain.001 (XML)")}</option>
                <option value="csv">{t("CSV for any bank", "যেকোনো ব্যাংকের জন্য CSV")}</option>
              </select>
            </label>
            <Button pending={busy === "file"} disabled={!!busy} onClick={() => act("file", `/payment-runs/${r.id}/file`, { method: "POST", body: JSON.stringify({ format: fmt }) },
              (x) => x.file?.id && download(x.file.id).catch(() => setMsg({ text: t("The file was made but did not download. Use Download below.", "ফাইল তৈরি হয়েছে কিন্তু ডাউনলোড হয়নি। নিচের ডাউনলোড চাপুন।"), bad: true })))}>
              {t("Make the bank file", "ব্যাংক ফাইল তৈরি করুন")}
            </Button>
            <Button variant="secondary" pending={busy === "drop"} disabled={!!busy} onClick={() => act("drop", `/payment-runs/${r.id}`, { method: "DELETE" })}>{t("Drop this run", "এই রান বাদ দিন")}</Button>
          </>
        ) : <p className="text-sm text-ink2">{t("An approver makes the bank file for this run.", "এই রানের ব্যাংক ফাইল একজন অনুমোদনকারী তৈরি করবেন।")}</p>)}
        {r.status !== "draft" && r.batch_id && <Button variant="secondary" onClick={() => download(r.batch_id!)}>{t("Download the bank file", "ব্যাংক ফাইল ডাউনলোড")}</Button>}
        {r.status === "file_made" && approver && (
          <Button pending={busy === "paid"} disabled={!!busy} onClick={() => act("paid", `/payment-runs/${r.id}/paid`, { method: "POST" })}>{t("The bank has paid it", "ব্যাংক পরিশোধ করেছে")}</Button>
        )}
        {r.status === "paid" && <Status value="paid" />}
        {msg && <p className={clsx("w-full text-sm", msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</p>}
      </div>
    </Sheet>
  );
}

function Runs() {
  const { t } = useLang();
  const session = useSession();
  const focus = useSearchParams().get("run");
  const router = useRouter();
  const q = useQuery({ queryKey: ["runs"], queryFn: () => api<Run[]>("/payment-runs") });
  const runs = q.data || [];
  const open = runs.filter((r) => r.status !== "paid");
  const done = runs.filter((r) => r.status === "paid");
  const approver = session?.role === "approver";
  return (
    <>
      <PageTitle title={t("Payment runs", "পেমেন্ট রান")} sub={t("Approved invoices grouped for one payment date, from plan to bank file to paid", "একটি পরিশোধের তারিখে একসাথে রাখা অনুমোদিত ইনভয়েস, পরিকল্পনা থেকে ব্যাংক ফাইল হয়ে পরিশোধ")}
        right={<Link href="/due" className="inline-flex h-9 items-center rounded-[2px] bg-ink px-3.5 text-sm font-medium text-on-ink no-underline hover:bg-ink2 max-sm:h-11">{t("Plan a run from what is due", "বাকির তালিকা থেকে রান পরিকল্পনা")}</Link>} />
      {focus && !runs.some((r) => r.id === focus) && q.isSuccess && <div className="mb-4"><Note>{t("That run was dropped.", "ওই রানটি বাদ দেওয়া হয়েছে।")} <button type="button" className={linkCls} onClick={() => router.replace("/payments")}>{t("Show all runs", "সব রান দেখুন")}</button></Note></div>}
      {q.isLoading ? <Loading rows={4} /> : q.isError ? <ErrorNote retry={() => q.refetch()}>{t("The payment runs did not load.", "পেমেন্ট রান লোড হয়নি।")}</ErrorNote>
        : runs.length === 0 ? <Sheet><Empty action={<Link href="/due" className={linkCls}>{t("Open what is due", "বাকির তালিকা খুলুন")}</Link>}>{t("No payment run yet. Choose approved invoices on What is due and give them a payment date.", "এখনো কোনো পেমেন্ট রান নেই। বাকির তালিকা থেকে অনুমোদিত ইনভয়েস বেছে পরিশোধের তারিখ দিন।")}</Empty></Sheet> : (
        <>
          {open.map((r) => <RunSheet key={r.id} run={r} approver={approver} />)}
          {done.length > 0 && (
            <Sheet title={t("Paid runs", "পরিশোধিত রান")}>
              <div className="overflow-x-auto"><table className="tbl min-w-[32rem] text-sm">
                <thead><tr><th>{t("Run", "রান")}</th><th>{t("Paid on", "পরিশোধের তারিখ")}</th><th className="r">{t("Invoices", "ইনভয়েস")}</th><th className="r">{t("Amount", "টাকা")}</th><th><span className="sr-only">{t("File", "ফাইল")}</span></th></tr></thead>
                <tbody>{done.map((r) => (
                  <tr key={r.id}>
                    <td className="font-medium">{r.name}</td>
                    <td className="num text-[13px]">{r.paid_at?.slice(0, 10)}</td>
                    <td className="r num">{r.invoice_count}</td>
                    <td className="r">{Object.entries(r.totals).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>)}</td>
                    <td className="r">{r.batch_id && <button type="button" className="text-[13px] text-cobalt underline-offset-4 hover:underline" onClick={() => download(r.batch_id!)}>{t("Bank file", "ব্যাংক ফাইল")}</button>}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            </Sheet>
          )}
        </>
      )}
    </>
  );
}

export default function Payments() {
  return <Suspense><Runs /></Suspense>;
}
