"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, eventsUrl, type Doc, type InvoiceSummary } from "@/lib/api";
import { DemoTour } from "@/components/Demo";
import { Button, Money, PageTitle, Sheet, Spinner, Status, Tab, linkCls } from "@/components/ui";
import { bnNum, ruleText, useLang } from "@/lib/i18n";
import { PageTop } from "@/components/bits";
import Mentions from "@/components/Mentions";
import FiledInvoice from "@/components/FiledInvoice";

type Row = { key: string; filename: string; id?: string; status: string; error?: string | null; doc?: Doc };
type System = { extractor: { name: "rules" | "gemini"; model: string | null }; receipts: { rules: number; gemini: number; of: number };
  documents: number; demo: { state: "idle" | "loading" | "loaded" | "failed"; error: string | null };
  uploads?: boolean; demo_mode?: boolean;
  model?: { provider: string; state: "closed" | "open" | "half_open"; failures_in_a_row?: number; open_until?: number | null; last_error?: string | null } };
const FINAL = ["done", "needs_review", "completed_with_errors", "failed", "rejected"];

function useDocProgress(row: Row, onDoc: (d: Doc) => void) {
  useEffect(() => {
    if (!row.id || FINAL.includes(row.status)) return;
    let stop = false;
    const pull = () => api<Doc>(`/documents/${row.id}`).then((d) => !stop && onDoc(d)).catch(() => {});
    pull();
    // server-sent events push page progress; a slow poll covers a dropped connection
    const es = new EventSource(eventsUrl(row.id));
    es.onmessage = () => pull();
    const t = setInterval(pull, 2000);
    return () => { stop = true; es.close(); clearInterval(t); };
  }, [row.id, row.status]); // eslint-disable-line react-hooks/exhaustive-deps
}

function UploadRow({ row, update }: { row: Row; update: (r: Partial<Row>) => void }) {
  const { t } = useLang();
  useDocProgress(row, (d) => update({ status: d.status, doc: d, error: d.error_message }));
  const [retrying, setRetrying] = useState(false);
  const d = row.doc;
  const busy = !FINAL.includes(row.status);
  const retry = async () => {
    setRetrying(true);
    try {
      await api(`/documents/${row.id}/reprocess`, { method: "POST", body: JSON.stringify({ scope: row.status === "failed" ? "all" : "failed_only" }) });
      update({ status: "processing", error: null });
    } catch (e: any) {
      update({ error: e.message });
    } finally {
      setRetrying(false);
    }
  };
  return (
    <li className="flex flex-wrap items-baseline gap-x-4 gap-y-1 border-b border-rule px-4 py-3 last:border-0">
      <span className="min-w-0 flex-1 truncate font-medium" title={row.filename}>{row.filename}</span>
      {d && d.page_count > 0 && <span className="num text-xs text-muted">{t(`${d.pages_done} of ${d.page_count} pages`, `${d.page_count} পাতার ${d.pages_done}টি`)}</span>}
      <span className="flex items-center gap-2">{busy && <Spinner />}<Status value={row.status} /></span>
      {row.id && FINAL.includes(row.status) && row.status !== "rejected" && <Link className={linkCls} href={`/documents/${row.id}`}>{t("Open", "খুলুন")}</Link>}
      {(row.status === "completed_with_errors" || row.status === "failed") && (
        <Button variant="secondary" onClick={retry} pending={retrying}>{t("Read again", "আবার পড়ুন")}</Button>
      )}
      {row.error && <p className="basis-full text-sm text-failed">{row.error}</p>}
    </li>
  );
}

/** one plain sentence: which extractor reads the invoices and what that means on real documents */
function Extractor({ sys }: { sys: System }) {
  const { t, lang } = useLang();
  const r = sys.receipts;
  if (sys.extractor.name === "gemini") {
    const m = sys.model;
    return (
      <>
        <details className="text-sm text-ink2">
          <summary className="cursor-pointer">{t(`Read with Gemini (${sys.extractor.model}).`, `Gemini (${sys.extractor.model}) দিয়ে পড়া।`)} <span className="text-cobalt">{t("What is this?", "এটা কী?")}</span></summary>
          <p className="mt-1">{t(`On 40 real shop receipts it got company, date and total all right on ${r.gemini} of ${r.of}. Every value it gives must still be found on the page.`,
            `৪০টি আসল দোকানের রসিদে এটি কোম্পানি, তারিখ আর মোট তিনটিই ঠিক পেয়েছে ${r.of}টির ${r.gemini}টিতে। এর দেওয়া প্রতিটি মান পাতায় খুঁজে পাওয়া যেতে হবে।`)}</p>
        </details>
        {/* the circuit breaker: when the model keeps failing, invoices are read offline and sent to review */}
        {m && m.state !== "closed" && (
          <p className="mt-2 text-sm text-review" role="status">
            {m.state === "open"
              ? t(`Gemini failed ${m.failures_in_a_row} times in a row, so it is resting until ${new Date((m.open_until || 0) * 1000).toLocaleTimeString()}. New invoices are read with the offline rules and sent to review.`,
                `Gemini পরপর ${bnNum(m.failures_in_a_row || 0, lang)} বার ব্যর্থ হয়েছে, তাই ${new Date((m.open_until || 0) * 1000).toLocaleTimeString()} পর্যন্ত বিরতিতে। নতুন ইনভয়েস অফলাইন নিয়মে পড়া হচ্ছে আর রিভিউতে যাচ্ছে।`)
              : t("Gemini is being tried again after a rest.", "বিরতির পর Gemini আবার চেষ্টা করা হচ্ছে।")}
          </p>
        )}
      </>
    );
  }
  return (
    <details className="text-sm text-ink2">
      <summary className="cursor-pointer">{t("Read with the offline rules.", "অফলাইন নিয়মে পড়া।")} <span className="text-cobalt">{t("What is this?", "এটা কী?")}</span></summary>
      <p className="mt-1">
        {t(`No Gemini key is set, so printed labels are read by rules. On 40 real shop receipts they got company, date and total all right on ${r.rules} of ${r.of}, where Gemini got ${r.gemini}. `,
          `Gemini কী নেই, তাই ছাপা লেবেল নিয়ম দিয়ে পড়া হয়। ৪০টি আসল দোকানের রসিদে কোম্পানি, তারিখ আর মোট তিনটিই ঠিক পেয়েছে ${bnNum(r.of, lang)}টির ${bnNum(r.rules, lang)}টিতে, যেখানে Gemini পেয়েছে ${bnNum(r.gemini, lang)}টিতে। `)}
        <a className={linkCls} href="https://github.com/FaiazPronoy/Hisab-Kitab#use-gemini-for-real-documents" target="_blank" rel="noreferrer">{t("How to add a free key", "বিনামূল্যের কী যোগ করার নিয়ম")}</a>
      </p>
    </details>
  );
}

function Welcome({ sys }: { sys: System }) {
  const { t } = useLang();
  const qc = useQueryClient();
  const [err, setErr] = useState<string | null>(null);
  const loading = sys.demo.state === "loading";
  const start = async () => {
    setErr(null);
    try {
      await api("/demo/load", { method: "POST" });
      qc.invalidateQueries({ queryKey: ["system"] });
    } catch (e: any) {
      setErr(e.message);
    }
  };
  return (
    <section className="grid items-center gap-x-16 gap-y-12 py-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)]" aria-labelledby="welcome-h">
      <div className="max-w-[46rem]">
      <h1 id="welcome-h" className="text-[30px] font-semibold tracking-[-0.025em]">{t("Nothing has arrived yet.", "এখনো কিছু আসেনি।")}</h1>
      <p className="mt-3 max-w-[56ch] text-base text-ink2">
        {t("Invoices that arrive by upload or email land here. Hisab Kitab reads each one, checks every value against its page, and keeps the doubtful ones for a reviewer.",
          "আপলোড বা ইমেইলে আসা ইনভয়েস এখানে আসে। হিসাব কিতাব প্রতিটি পড়ে, প্রতিটি মান তার পাতার সাথে মিলিয়ে দেখে, আর সন্দেহজনকগুলো রিভিউয়ারের জন্য রাখে।")}
      </p>
      <div className="mt-6 flex flex-wrap items-center gap-4">
        <Button onClick={start} pending={loading}>{loading ? t("Loading the demo batch", "ডেমো ব্যাচ লোড হচ্ছে") : t("Load the demo batch", "ডেমো ব্যাচ লোড করুন")}</Button>
        <span className="text-[13px] text-muted">{t("About 15 files: clean, scanned and broken PDFs, a wrong total, new bank details, a ledger, purchase orders and Bangladeshi VAT invoices", "প্রায় ১৫টি ফাইল: পরিষ্কার, স্ক্যান আর ভাঙা PDF, ভুল যোগফল, নতুন ব্যাংক তথ্য, লেজার, ক্রয় আদেশ আর বাংলাদেশি ভ্যাট চালান")}</span>
      </div>
      {loading && <p className="mt-3 text-sm text-ink2" role="status">{t("Reading the files. The pile fills in as each one is finished.", "ফাইলগুলো পড়া হচ্ছে। প্রতিটি শেষ হলেই স্তূপে যোগ হবে।")}</p>}
      {(err || sys.demo.error) && <p className="mt-3 text-sm text-failed" role="alert">{err || sys.demo.error}</p>}
      <div className="mt-8 border-t border-rule pt-4"><Extractor sys={sys} /></div>
      </div>
      <FiledInvoice />
    </section>
  );
}

function problemLine(i: InvoiceSummary, t: (en: string, bn: string) => string, lang: "en" | "bn") {
  const bad = (i.findings.critical || 0) + (i.findings.error || 0);
  const warn = i.findings.warning || 0;
  if (bad) return <span className="text-failed">{t(`${bad} ${bad === 1 ? "error" : "errors"}`, `${bnNum(bad, lang)}টি ত্রুটি`)}{warn ? t(`, ${warn} to check`, `, ${bnNum(warn, lang)}টি দেখার`) : ""}</span>;
  return <span className="text-review">{t(`${warn} to check`, `${bnNum(warn, lang)}টি দেখার`)}</span>;
}

/** the review pile: the invoice on top is shown as its own first page, the rest sit under it */
function Pile() {
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["queue"], queryFn: () => api<(InvoiceSummary & { filename?: string })[]>("/review-queue?limit=200"), refetchInterval: 5000 });
  const rows = q.data || [];
  if (q.isLoading) return <Sheet><p className="px-4 py-4 text-sm text-muted">{t("Loading", "লোড হচ্ছে")}</p></Sheet>;
  if (q.isError) return <Sheet><p className="px-4 py-4 text-sm text-failed">{t("The review list did not load.", "রিভিউ তালিকা লোড হয়নি।")} <button type="button" className="underline" onClick={() => q.refetch()}>{t("Try again", "আবার চেষ্টা")}</button></p></Sheet>;
  if (!rows.length) return <Sheet><p className="px-5 py-6 text-base text-ink2">{t("The pile is empty. Every invoice that came in passed its checks or has been approved.", "স্তূপ খালি। যত ইনভয়েস এসেছে, সব যাচাই পাস করেছে বা অনুমোদিত।")}</p></Sheet>;
  const [top, ...rest] = rows;
  return <PileView top={top} rest={rest} all={rows.length} />;
}

function PileView({ top, rest, all }: { top: InvoiceSummary & { filename?: string }; rest: (InvoiceSummary & { filename?: string })[]; all: number }) {
  const { t, lang } = useLang();
  // the problem the reviewer should look at first, marked on the page like a pen would
  const detail = useQuery({ queryKey: ["inv", top.id], queryFn: () => api<any>(`/invoices/${top.id}`) });
  const order = ["critical", "error", "warning", "info"];
  const first = (detail.data?.findings_list || []).filter((f: any) => f.field && detail.data.fields?.[f.field]?.bbox)
    .sort((a: any, b: any) => order.indexOf(a.severity) - order.indexOf(b.severity))[0];
  const box: number[] | undefined = first ? detail.data.fields[first.field].bbox : undefined;
  return (
    <section aria-labelledby="pile-h">
      <Tab><span id="pile-h">{t("On top of the pile", "স্তূপের উপরে")}</span></Tab>
      <div className="relative">
        {/* the next two invoices peek out from under the top one */}
        {rest.slice(0, 2).map((r, k) => (
          <div key={r.id} aria-hidden className="paper absolute inset-x-0 top-0 h-full rounded-[2px]"
            style={{ transform: `translate(${(k + 1) * 6}px, ${(k + 1) * 6}px) rotate(${k ? -0.6 : 0.5}deg)`, zIndex: 0 }} />
        ))}
        <article className="paper relative z-10 grid gap-6 rounded-[4px] rounded-tl-none p-5 sm:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
          <PageTop docId={top.document_id} page={top.page_start} height={232} zoom={1.7} boxes={box ? [box] : []} alt={t(`First page of ${top.filename || "the invoice"}`, `${top.filename || "ইনভয়েসের"} প্রথম পাতা`)} />
          <div className="flex min-w-0 flex-col">
            <p className="text-[13px] text-muted">{top.filename}</p>
            <h3 className="mt-1 text-[22px] leading-tight font-semibold tracking-[-0.01em]">{top.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</h3>
            <p className="mt-2 flex flex-wrap items-baseline gap-x-4 text-sm">
              <span className="num text-ink2">{top.invoice_number || t("no number", "নম্বর নেই")}</span>
              <Money v={top.total} ccy={top.currency} className="text-base text-ink" />
            </p>
            <p className="mt-2 text-sm font-medium">{problemLine(top, t, lang)}</p>
            {first && <p className="mt-1 text-sm text-ink2"><span className="num text-xs text-cobalt">{first.rule_code}</span> {ruleText(first.rule_code, first.message, lang)}</p>}
            <div className="mt-auto pt-5">
              <Link href={`/invoices/${top.id}`} className="inline-flex h-10 items-center rounded-[2px] bg-ink px-4 text-sm font-medium text-on-ink no-underline hover:bg-ink2 max-sm:h-11">{t("Review this invoice", "এই ইনভয়েস রিভিউ করুন")}</Link>
            </div>
          </div>
        </article>
      </div>
      {rest.length > 0 && (
        <div className="mt-8">
          <h3 className="mb-2 text-sm font-semibold text-ink2">{t(`Under it, ${rest.length} more`, `এর নিচে আরও ${bnNum(rest.length, lang)}টি`)}</h3>
          <ul className="border-t border-rule">
            {rest.slice(0, 8).map((i) => (
              <li key={i.id} className="border-b border-rule">
                <Link href={`/invoices/${i.id}`} className="grid grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-4 gap-y-0.5 px-1 py-2.5 no-underline hover:bg-folder/70 sm:grid-cols-[minmax(0,1fr)_9rem_8rem]">
                  <span className="truncate font-medium text-ink">{i.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</span>
                  <span className="text-right text-[13px] font-medium max-sm:order-4 max-sm:text-left">{problemLine(i, t, lang)}</span>
                  <Money v={i.total} ccy={i.currency} className="text-right text-sm max-sm:order-2" />
                </Link>
              </li>
            ))}
          </ul>
          {rest.length > 8 && <Link href="/review" className={clsx(linkCls, "mt-3 inline-block text-sm")}>{t(`See all ${all}`, `সব ${bnNum(all, lang)}টি দেখুন`)}</Link>}
        </div>
      )}
    </section>
  );
}

export default function Inbox() {
  const { t, lang } = useLang();
  const sys = useQuery({ queryKey: ["system"], queryFn: () => api<System>("/system"),
    refetchInterval: (q) => (q.state.data?.demo.state === "loading" ? 2000 : false) });
  const qc = useQueryClient();
  const [rows, setRows] = useState<Row[]>([]);
  const [drag, setDrag] = useState(false);
  const [sending, setSending] = useState(false);
  const [role, setRole] = useState("auto");
  const [err, setErr] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const prevState = useRef<string | undefined>(undefined);

  // when the demo finishes loading, refresh everything that counts documents
  useEffect(() => {
    const s = sys.data?.demo.state;
    if (prevState.current === "loading" && s !== "loading") qc.invalidateQueries();
    prevState.current = s;
  }, [sys.data?.demo.state, qc]);

  const send = async (files: FileList | File[]) => {
    const list = Array.from(files);
    if (!list.length) return;
    setSending(true);
    setErr(null);
    const form = new FormData();
    list.forEach((f) => form.append("files", f));
    form.append("role", role);
    try {
      const res = await api<any[]>("/documents", { method: "POST", body: form });
      setRows((r) => [...res.map((x, i) => ({
        key: `${Date.now()}-${i}`, filename: x.filename, id: x.document_id, status: x.status,
        error: x.error_message || (x.duplicate_of ? t("Already uploaded; this is the earlier copy.", "আগেই আপলোড করা; এটি আগের কপি।") : null),
      })), ...r]);
      qc.invalidateQueries({ queryKey: ["system"] });
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setSending(false);
      if (input.current) input.current.value = "";
    }
  };

  // every hook runs on every render, before any early return
  const m = useQuery({ queryKey: ["metrics"], queryFn: () => api<any>("/metrics/summary"), refetchInterval: 15000 });
  if (sys.data && sys.data.documents === 0 && rows.length === 0) return <Welcome sys={sys.data} />;
  const waiting = m.data?.needs_review ?? 0;
  const unpaid = m.data?.approved_unpaid ?? 0;

  return (
    <>
      <PageTitle title={t("Inbox", "ইনবক্স")} sub={m.data ? t(
        `${waiting} ${waiting === 1 ? "invoice waits" : "invoices wait"} for a reviewer, and ${unpaid} approved ${unpaid === 1 ? "invoice is" : "invoices are"} not paid yet`,
        `${bnNum(waiting, lang)}টি ইনভয়েস রিভিউর অপেক্ষায়, আর ${bnNum(unpaid, lang)}টি অনুমোদিত ইনভয়েস এখনো পরিশোধ হয়নি`) : undefined} />
      <DemoTour />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-10 xl:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <Pile />
        <aside className="min-w-0 space-y-6" aria-label={t("Add invoices", "ইনভয়েস যোগ করুন")}>
          <Mentions />
          {sys.data?.uploads === false ? (
            <div className="rounded-[4px] border border-dashed border-control bg-back/60 p-5">
              <h2 className="text-base font-semibold">{t("Uploads are off in this demo", "এই ডেমোতে আপলোড বন্ধ")}</h2>
              <p className="mt-1 text-[13px] text-ink2">{t("Every document here is a built-in synthetic sample, so nobody sees another visitor's files.", "এখানের সব ডকুমেন্ট বানানো নমুনা, তাই কেউ অন্যের ফাইল দেখে না।")}</p>
            </div>
          ) : <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false); }}
            onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files); }}
            className={clsx("rounded-[4px] border border-dashed p-5 transition-colors", drag ? "border-cobalt bg-cobalt-wash" : "border-control bg-back/60")}
          >
            <h2 className="text-base font-semibold">{drag ? t("Let go to add them", "ছেড়ে দিলেই যোগ হবে") : t("Add invoices", "ইনভয়েস যোগ করুন")}</h2>
            <p className="mt-1 text-[13px] text-ink2" id="types">{t("Drop files here. PDFs up to about 1,000 pages, scans, photos, Excel and CSV", "ফাইল এখানে ছাড়ুন। প্রায় ১,০০০ পাতার PDF, স্ক্যান, ছবি, Excel আর CSV")}</p>
            <Button onClick={() => input.current?.click()} pending={sending} aria-describedby="types" className="mt-4 w-full">{sending ? t("Uploading", "আপলোড হচ্ছে") : t("Choose files", "ফাইল বাছুন")}</Button>
            <input ref={input} type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
              onChange={(e) => e.target.files && send(e.target.files)} />
            <label className="mt-4 grid gap-1 text-[13px] text-ink2">
              {t("A spreadsheet is", "স্প্রেডশিট হলো")}
              <select value={role} onChange={(e) => setRole(e.target.value)} className="h-9 rounded-[2px] border border-control bg-sheet px-2 text-[13px] text-ink max-sm:h-11">
                <option value="auto">{t("worked out from its headers", "হেডার দেখে বোঝা হবে")}</option>
                <option value="invoices">{t("a list of invoices", "ইনভয়েসের তালিকা")}</option>
                <option value="ledger">{t("payment records (a ledger)", "পেমেন্টের হিসাব (লেজার)")}</option>
                <option value="purchase_orders">{t("purchase orders", "ক্রয় আদেশ")}</option>
              </select>
            </label>
          </div>}
          {err && <p className="text-sm text-failed" role="alert">{err}</p>}
          {rows.length > 0 && (
            <Sheet title={t("Just added", "এইমাত্র যোগ করা")}>
              <ul>{rows.map((r) => <UploadRow key={r.key} row={r} update={(u) => setRows((all) => all.map((x) => (x.key === r.key ? { ...x, ...u } : x)))} />)}</ul>
            </Sheet>
          )}
          {sys.data && <div className="border-t border-rule pt-4"><Extractor sys={sys.data} /></div>}
        </aside>
      </div>
    </>
  );
}
