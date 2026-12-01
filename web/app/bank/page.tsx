"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useRef, useState } from "react";
import { IfUploads } from "@/components/Demo";
import { useSession } from "@/components/Shell";
import { Button, Empty, ErrorNote, Loading, Money, Note, PageTitle, Sheet, Status, inputCls, linkCls } from "@/components/ui";
import { api, raw } from "@/lib/api";
import { bnNum, useLang } from "@/lib/i18n";

type Pay = { id: string; end_to_end_id: string; amount: string; currency: string; status: string; creditor_name: string | null;
  creditor_account: string | null; invoice_number: string | null; supplier_name: string | null; run_id: string | null; sent_at?: string | null };
type Line = { id: number; booking_date: string | null; amount: string; currency: string; end_to_end_id: string | null; bank_reference: string | null;
  counterparty_name: string | null; counterparty_account: string | null; description: string | null; status: string; tier: string | null;
  problem: string | null; reason: string | null; evidence: Record<string, any>; payments: Pay[] };
type Overview = { counts: Record<string, number>; confirmed: Line[]; needs_attention: Line[]; unmatched: Line[]; stale_payments: Pay[] };
type Statement = { id: string; filename: string; format: string; account: string | null; currency: string | null; balance_ok: boolean | null;
  balance_difference: string | null; lines_in_file: number; lines_added: number; lines_known: number; created_at: string };
type Profile = { id: number; name: string };

const PROBLEM: Record<string, [string, string]> = {
  amount_mismatch: ["Amount differs (a bank fee?)", "টাকার অঙ্ক আলাদা (ব্যাংক চার্জ?)"], wrong_currency: ["Different currency", "মুদ্রা আলাদা"],
  wrong_beneficiary: ["Paid to another account", "অন্য অ্যাকাউন্টে গেছে"], two_matches: ["Two payments could fit", "দুটি পেমেন্ট মিলতে পারে"],
  duplicate_debit: ["Paid twice", "দুবার কাটা হয়েছে"], dated_before_file: ["Dated before the bank file", "ব্যাংক ফাইলের আগের তারিখ"],
  no_payment_record: ["No payment on file", "কোনো পেমেন্ট রেকর্ড নেই"], partial_return: ["Came back with another amount", "অন্য অঙ্কে ফেরত"],
  payment_not_open: ["Payment already closed", "পেমেন্ট আগেই বন্ধ"],
};
const TIER: Record<string, [string, string]> = {
  "1": ["by bank reference", "ব্যাংক রেফারেন্সে"], "2": ["by invoice number", "ইনভয়েস নম্বরে"], "3": ["by amount and name", "অঙ্ক আর নামে"],
  bulk: ["one debit for a run", "পুরো রানের এক ডেবিট"],
};

/** a bank line and the payment it may be, field by field; a field that differs is marked */
function SideBySide({ line, pay }: { line: Line; pay?: Pay }) {
  const { t } = useLang();
  const out = (v: string) => (v.startsWith("-") ? v.slice(1) : v);
  const rows: [string, string, React.ReactNode, React.ReactNode, boolean][] = [
    [t("Amount", "অঙ্ক"), "", <Money key="a" v={out(line.amount)} ccy={line.currency} />, pay ? <Money key="b" v={pay.amount} ccy={pay.currency} /> : "-",
      !!pay && (out(line.amount) !== pay.amount || line.currency !== pay.currency)],
    [t("Account", "অ্যাকাউন্ট"), "", line.counterparty_account || "-", pay?.creditor_account || "-",
      !!pay && !!line.counterparty_account && !!pay.creditor_account && line.counterparty_account !== pay.creditor_account.replace(/\s/g, "").toUpperCase()],
    [t("Name", "নাম"), "", line.counterparty_name || "-", pay?.creditor_name || "-", false],
    [t("Reference", "রেফারেন্স"), "", line.end_to_end_id || line.description || "-", pay ? `${pay.end_to_end_id}${pay.invoice_number ? `, ${pay.invoice_number}` : ""}` : "-", false],
  ];
  return (
    <table className="tbl text-[13px]">
      <thead><tr><th className="w-24"><span className="sr-only">{t("Field", "ঘর")}</span></th><th>{t("Bank line", "ব্যাংকের লাইন")}</th><th>{t("Payment", "পেমেন্ট")}</th></tr></thead>
      <tbody>
        {rows.map(([label, , a, b, differs]) => (
          <tr key={label} className={clsx(differs && "[&>td]:bg-failed-wash")}>
            <td className="text-ink2">{label}{differs && <span className="block text-[12px] font-semibold text-failed">{t("differs", "আলাদা")}</span>}</td>
            <td className={label === t("Name", "নাম") ? "break-words" : "num break-all"}>{a}</td><td className={label === t("Name", "নাম") ? "break-words" : "num break-all"}>{b}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Attention({ line, approver, done }: { line: Line; approver: boolean; done: () => void }) {
  const { t } = useLang();
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const label = line.problem ? PROBLEM[line.problem] : null;
  const decide = async (action: string) => {
    setBusy(action);
    setErr(null);
    try {
      await api(`/bank-lines/${line.id}/decide`, { method: "POST", body: JSON.stringify({ action, reason }) });
      setReason("");
      done();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <li className="border-b border-rule px-5 py-4 last:border-0">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="num text-[13px] text-ink2">{line.booking_date}</span>
        <span className={clsx("text-sm font-semibold", line.status === "suggested" ? "text-cobalt" : "text-failed")}>
          {line.status === "suggested" ? t("Suggested match", "সম্ভাব্য মিল") : label ? t(label[0], label[1]) : t("Exception", "গরমিল")}
        </span>
        {line.tier && TIER[line.tier] && <span className="text-[13px] text-muted">{t(TIER[line.tier][0], TIER[line.tier][1])}</span>}
      </div>
      <div className="mt-2 grid gap-4 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div className="min-w-0 overflow-x-auto rounded-[2px] border border-rule">
          {line.payments.length <= 1 ? <SideBySide line={line} pay={line.payments[0]} />
            : <div className="space-y-2 p-3 text-[13px]">{line.payments.map((p) => <p key={p.id}><span className="font-medium">{p.supplier_name}</span> <span className="num text-muted">{p.invoice_number}</span> <Money v={p.amount} ccy={p.currency} /></p>)}</div>}
        </div>
        {approver ? (
          <div className="space-y-2 text-[13px]">
            <label className="block text-ink2">{t("Why (kept with the payment)", "কেন (পেমেন্টের সাথে থাকবে)")}
              <input value={reason} onChange={(e) => setReason(e.target.value)} className={clsx(inputCls, "mt-1 block w-full")}
                placeholder={t("For example: 25.00 is our bank's fee, booked apart", "যেমন: ২৫.০০ আমাদের ব্যাংকের চার্জ, আলাদা কাটা")} />
            </label>
            <div className="flex flex-wrap gap-2">
              {line.payments.length > 0 && <Button pending={busy === "accept"} disabled={!!busy || reason.trim().length < 10} onClick={() => decide("accept")}>
                {line.payments.length > 1 && line.tier !== "bulk" ? t("Confirm all of them", "সবগুলো নিশ্চিত") : t("Confirm the payment", "পেমেন্ট নিশ্চিত")}</Button>}
              {line.payments.length > 0 && <Button variant="secondary" pending={busy === "fail"} disabled={!!busy || reason.trim().length < 10} onClick={() => decide("fail")}>{t("Payment failed", "পেমেন্ট ব্যর্থ")}</Button>}
              <Button variant="secondary" pending={busy === "ignore"} disabled={!!busy || reason.trim().length < 10} onClick={() => decide("ignore")}>{t("Not ours", "আমাদের নয়")}</Button>
            </div>
            {err && <p className="text-failed" role="alert">{err}</p>}
          </div>
        ) : <p className="text-[13px] text-ink2">{t("An approver settles this line.", "একজন অনুমোদনকারী এই লাইনটি মীমাংসা করবেন।")}</p>}
      </div>
    </li>
  );
}

function Upload({ done }: { done: (msg: string) => void }) {
  const { t } = useLang();
  const file = useRef<HTMLInputElement>(null);
  const profiles = useQuery({ queryKey: ["bank-profiles"], queryFn: () => api<Profile[]>("/bank-profiles") });
  const [profile, setProfile] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const send = async () => {
    const f = file.current?.files?.[0];
    if (!f) return setErr(t("Choose a statement file first.", "আগে একটি স্টেটমেন্ট ফাইল বাছুন।"));
    setBusy(true);
    setErr(null);
    try {
      const body = new FormData();
      body.append("file", f);
      if (profile) body.append("profile", profile);
      const r = await api<any>("/bank-statements", { method: "POST", body });
      const counts = Object.entries(r.reconciliation || {}).map(([k, v]) => `${v} ${k}`).join(", ") || t("nothing new to match", "মেলানোর মতো নতুন কিছু নেই");
      const bal = r.balance_ok === false ? t(` Balances do not add up by ${r.balance_difference}.`, ` ব্যালান্স ${r.balance_difference} মেলেনি।`) : "";
      done(t(`${r.lines_added} new lines, ${r.lines_known} already known. Matched: ${counts}.`, `${r.lines_added}টি নতুন লাইন, ${r.lines_known}টি আগেই ছিল। মিল: ${counts}।`) + bal);
      if (file.current) file.current.value = "";
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="flex flex-wrap items-end gap-3">
      <label className="text-[13px] text-ink2">{t("Statement (camt.053, CSV or XLSX)", "স্টেটমেন্ট (camt.053, CSV বা XLSX)")}
        <input ref={file} type="file" accept=".xml,.csv,.xlsx" className="mt-1 block text-sm text-ink file:mr-3 file:h-9 file:rounded-[2px] file:border file:border-control file:bg-sheet file:px-3 file:text-ink" />
      </label>
      <label className="text-[13px] text-ink2">{t("Bank layout", "ব্যাংকের ধরন")}
        <select value={profile} onChange={(e) => setProfile(e.target.value)} className={clsx(inputCls, "mt-1 block")}>
          <option value="">{t("Read the headers", "শিরোনাম থেকে পড়ুন")}</option>
          {(profiles.data || []).map((p) => <option key={p.id} value={p.name}>{p.name}</option>)}
        </select>
      </label>
      <Button pending={busy} onClick={send}>{t("Upload and match", "আপলোড করে মেলান")}</Button>
      {err && <p className="w-full text-sm text-failed" role="alert">{err}</p>}
    </div>
  );
}

function SaveLayout({ done }: { done: () => void }) {
  const { t } = useLang();
  const fields: [string, [string, string]][] = [["booking_date", ["Date column", "তারিখের কলাম"]], ["description", ["Details column", "বিবরণের কলাম"]],
    ["amount", ["Signed amount column", "চিহ্নসহ অঙ্কের কলাম"]], ["debit", ["Withdrawal column", "উত্তোলনের কলাম"]], ["credit", ["Deposit column", "জমার কলাম"]],
    ["counterparty_name", ["Beneficiary column", "প্রাপকের কলাম"]], ["end_to_end_id", ["Payment reference column", "পেমেন্ট রেফারেন্সের কলাম"]]];
  const [name, setName] = useState("");
  const [cols, setCols] = useState<Record<string, string>>({});
  const [ccy, setCcy] = useState("BDT");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      const mapping = Object.fromEntries(Object.entries(cols).filter(([, v]) => v.trim()));
      await api("/bank-profiles", { method: "POST", body: JSON.stringify({ name, mapping, currency: ccy || null, day_first: true }) });
      setMsg({ text: t("Saved. Choose it when you upload this bank's statement.", "সংরক্ষিত। এই ব্যাংকের স্টেটমেন্ট আপলোডের সময় এটি বাছুন।") });
      done();
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <details className="mt-4 text-sm">
      <summary className="cursor-pointer text-cobalt">{t("Save the columns of a new bank", "নতুন ব্যাংকের কলাম সংরক্ষণ")}</summary>
      <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <label className="text-[13px] text-ink2">{t("Bank name", "ব্যাংকের নাম")}<input value={name} onChange={(e) => setName(e.target.value)} className={clsx(inputCls, "mt-1 block w-full")} /></label>
        <label className="text-[13px] text-ink2">{t("Currency", "মুদ্রা")}<input value={ccy} onChange={(e) => setCcy(e.target.value.toUpperCase().slice(0, 3))} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
        {fields.map(([k, l]) => (
          <label key={k} className="text-[13px] text-ink2">{t(l[0], l[1])}
            <input value={cols[k] || ""} onChange={(e) => setCols({ ...cols, [k]: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")} placeholder={t("header as printed", "যেমন ছাপা")} />
          </label>
        ))}
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button variant="secondary" pending={busy} disabled={!name.trim()} onClick={save}>{t("Save the columns", "কলাম সংরক্ষণ")}</Button>
        {msg && <span className={clsx("text-sm", msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</span>}
      </div>
    </details>
  );
}

function LineTable({ lines, empty }: { lines: Line[]; empty: string }) {
  const { t } = useLang();
  if (!lines.length) return <Empty>{empty}</Empty>;
  return (
    <div className="overflow-x-auto">
      <table className="tbl min-w-[40rem] text-sm">
        <thead><tr><th>{t("Booked", "তারিখ")}</th><th>{t("Paid to or from", "কাকে বা কার থেকে")}</th><th>{t("Reference", "রেফারেন্স")}</th><th className="r">{t("Amount", "অঙ্ক")}</th><th>{t("Result", "ফল")}</th></tr></thead>
        <tbody>
          {lines.map((l) => (
            <tr key={l.id}>
              <td className="num whitespace-nowrap text-[13px]">{l.booking_date}</td>
              <td>{l.counterparty_name || l.payments[0]?.supplier_name || "-"}{l.payments[0]?.invoice_number && <span className="num ml-2 text-xs text-muted">{l.payments[0].invoice_number}</span>}</td>
              <td className="num max-w-[16rem] truncate text-[13px] text-ink2" title={l.end_to_end_id || l.description || ""}>{l.end_to_end_id || l.description || "-"}</td>
              <td className="r"><Money v={l.amount} ccy={l.currency} /></td>
              <td><Status value={l.status} />{l.tier && TIER[l.tier] && <span className="block text-[12px] text-muted">{t(TIER[l.tier][0], TIER[l.tier][1])}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function Bank() {
  const { t, lang } = useLang();
  const session = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["reconciliation"], queryFn: () => api<Overview>("/reconciliation") });
  const statements = useQuery({ queryKey: ["bank-statements"], queryFn: () => api<Statement[]>("/bank-statements") });
  const [note, setNote] = useState<string | null>(null);
  const approver = session?.role === "approver";
  const refresh = () => {
    for (const k of ["reconciliation", "bank-statements", "runs", "payables", "metrics", "bank-profiles"]) qc.invalidateQueries({ queryKey: [k] });
  };
  const exportCsv = async () => {
    const r = await raw("/reconciliation/export.csv");
    const url = URL.createObjectURL(await r.blob());
    const a = document.createElement("a");
    a.href = url;
    a.download = "bank-reconciliation.csv";
    a.click();
    URL.revokeObjectURL(url);
  };
  const d = q.data;
  return (
    <>
      <PageTitle title={t("Bank reconciliation", "ব্যাংক মেলানো")} right={<button type="button" className={linkCls} onClick={exportCsv}>{t("Download as CSV", "CSV ডাউনলোড")}</button>} />
      <Sheet className="mb-6"><div className="px-5 py-4"><IfUploads><Upload done={(m) => { setNote(m); refresh(); }} />{approver && <SaveLayout done={refresh} />}</IfUploads></div></Sheet>
      {note && <div className="mb-6"><Note>{note}</Note></div>}
      {q.isLoading ? <Loading rows={5} /> : q.isError || !d ? <ErrorNote retry={() => q.refetch()}>{t("Reconciliation did not load.", "মেলানোর তালিকা লোড হয়নি।")}</ErrorNote> : (
        <>
          <Sheet title={t("Needs attention", "দেখা দরকার")} meta={bnNum(d.needs_attention.length + d.stale_payments.length, lang)} className="mb-6">
            {d.needs_attention.length === 0 && d.stale_payments.length === 0 ? <Empty>{t("Nothing waits for a decision.", "সিদ্ধান্তের অপেক্ষায় কিছু নেই।")}</Empty> : (
              <ul>{d.needs_attention.map((l) => <Attention key={l.id} line={l} approver={approver} done={refresh} />)}</ul>
            )}
            {d.stale_payments.length > 0 && (
              <div className="border-t border-rule px-5 py-3">
                <p className="text-sm font-semibold">{t("Sent, but on no statement yet", "পাঠানো হয়েছে, কিন্তু কোনো স্টেটমেন্টে নেই")}</p>
                <ul className="mt-1 text-[13px]">{d.stale_payments.map((p) => (
                  <li key={p.id} className="py-0.5"><span className="font-medium">{p.supplier_name}</span> <span className="num text-muted">{p.invoice_number}</span> <Money v={p.amount} ccy={p.currency} /> <span className="text-ink2">{t("sent", "পাঠানো")} {p.sent_at?.slice(0, 10)}</span></li>
                ))}</ul>
              </div>
            )}
          </Sheet>
          <Sheet title={t("Bank lines with no payment", "পেমেন্ট ছাড়া ব্যাংকের লাইন")} meta={bnNum(d.unmatched.length, lang)} className="mb-6">
            {d.unmatched.length > 0 && approver ? <ul>{d.unmatched.map((l) => <Attention key={l.id} line={l} approver={approver} done={refresh} />)}</ul>
              : <LineTable lines={d.unmatched} empty={t("Every money-out line matches a payment.", "প্রতিটি খরচের লাইন কোনো পেমেন্টের সাথে মিলেছে।")} />}
          </Sheet>
          <Sheet title={t("Confirmed by the bank", "ব্যাংক নিশ্চিত করেছে")} meta={bnNum(d.confirmed.length, lang)} className="mb-6">
            <LineTable lines={d.confirmed} empty={t("No payment is confirmed by a statement yet. Upload one above.", "এখনো কোনো পেমেন্ট স্টেটমেন্টে নিশ্চিত হয়নি। ওপরে একটি আপলোড করুন।")} />
          </Sheet>
          {(statements.data || []).length > 0 && (
            <Sheet title={t("Statements read", "পড়া স্টেটমেন্ট")}>
              <div className="overflow-x-auto"><table className="tbl min-w-[36rem] text-sm">
                <thead><tr><th>{t("File", "ফাইল")}</th><th>{t("Account", "অ্যাকাউন্ট")}</th><th className="r">{t("New lines", "নতুন লাইন")}</th><th className="r">{t("Already known", "আগেই ছিল")}</th><th>{t("Balances", "ব্যালান্স")}</th></tr></thead>
                <tbody>{(statements.data || []).map((s) => (
                  <tr key={s.id}>
                    <td className="max-w-[16rem] truncate" title={s.filename}>{s.filename}</td>
                    <td className="num text-[13px]">{s.account ? `...${s.account.slice(-6)}` : "-"}</td>
                    <td className="r num">{s.lines_added}</td><td className="r num">{s.lines_known}</td>
                    <td className="text-[13px]">{s.balance_ok === null ? <span className="text-muted">{t("not printed", "ছাপা নেই")}</span>
                      : s.balance_ok ? <span className="text-passed">{t("add up", "মিলেছে")}</span> : <span className="text-failed">{t(`off by ${s.balance_difference}`, `${s.balance_difference} গরমিল`)}</span>}</td>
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
