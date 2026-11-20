"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { api, eventsUrl, type Doc, type InvoiceSummary } from "@/lib/api";
import { Button, Money, PageTitle, Sheet, Spinner, Status, linkCls } from "@/components/ui";
import { bnNum, useLang } from "@/lib/i18n";

type Row = { key: string; filename: string; id?: string; status: string; error?: string | null; doc?: Doc };
type System = { extractor: { name: "rules" | "gemini"; model: string | null }; receipts: { rules: number; gemini: number; of: number };
  documents: number; demo: { state: "idle" | "loading" | "loaded" | "failed"; error: string | null } };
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
  const { t } = useLang();
  const r = sys.receipts;
  if (sys.extractor.name === "gemini") {
    return <p className="text-sm text-ink2">{t(`Reading with Gemini (${sys.extractor.model}). On 40 real shop receipts it got company, date and total all right on ${r.gemini} of ${r.of}.`,
      `Gemini (${sys.extractor.model}) দিয়ে পড়া হচ্ছে। ৪০টি আসল দোকানের রসিদে এটি কোম্পানি, তারিখ আর মোট তিনটিই ঠিক পেয়েছে ${r.of}টির ${r.gemini}টিতে।`)}</p>;
  }
  return (
    <p className="text-sm text-ink2">
      {t(`Reading with the offline rules, because no Gemini key is set. They read printed labels: on 40 real shop receipts they got company, date and total all right on ${r.rules} of ${r.of}, where Gemini got ${r.gemini}. `,
        `Gemini কী নেই, তাই অফলাইন নিয়ম দিয়ে পড়া হচ্ছে। এগুলো ছাপা লেবেল খোঁজে: ৪০টি আসল দোকানের রসিদে কোম্পানি, তারিখ আর মোট তিনটিই ঠিক পেয়েছে ${r.of}টির ${r.rules}টিতে, যেখানে Gemini পেয়েছে ${r.gemini}টিতে। `)}
      <a className={linkCls} href="https://github.com/FaiazPronoy/Hisab-Kitab#use-gemini-for-real-documents" target="_blank" rel="noreferrer">{t("How to add a free key", "বিনামূল্যের কী যোগ করার নিয়ম")}</a>
    </p>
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
    <section className="max-w-[46rem] py-6" aria-labelledby="welcome-h">
      <h1 id="welcome-h" className="text-[30px] font-semibold tracking-[-0.025em]">{t("Nothing has arrived yet.", "এখনো কিছু আসেনি।")}</h1>
      <p className="mt-3 max-w-[56ch] text-base text-ink2">
        {t("Hisab Kitab reads supplier invoices and checks every value against the page. Doubtful invoices wait here for a person; approved ones are paid and exported.",
          "হিসাব কিতাব সরবরাহকারীর ইনভয়েস পড়ে আর প্রতিটি মান পাতার সাথে মিলিয়ে দেখে। সন্দেহজনকগুলো এখানে মানুষের জন্য অপেক্ষা করে; অনুমোদিতগুলোর পেমেন্ট আর হিসাবে তোলা হয়।")}
      </p>
      <div className="mt-6 flex flex-wrap items-center gap-4">
        <Button onClick={start} pending={loading}>{loading ? t("Loading the demo batch", "ডেমো ব্যাচ লোড হচ্ছে") : t("Load the demo batch", "ডেমো ব্যাচ লোড করুন")}</Button>
        <span className="text-[13px] text-muted">{t("13 files: clean, scanned, broken, a wrong total, new bank details, a ledger and purchase orders.", "১৩টি ফাইল: পরিষ্কার, স্ক্যান, ভাঙা, ভুল যোগফল, নতুন ব্যাংক তথ্য, লেজার আর ক্রয় আদেশ।")}</span>
      </div>
      {loading && <p className="mt-3 text-sm text-ink2" role="status">{t("Reading the files. This takes about a minute; the page fills in by itself.", "ফাইলগুলো পড়া হচ্ছে। প্রায় এক মিনিট লাগে; পাতা নিজেই ভরে যাবে।")}</p>}
      {(err || sys.demo.error) && <p className="mt-3 text-sm text-failed" role="alert">{err || sys.demo.error}</p>}
      <div className="mt-8 border-t border-rule pt-4"><Extractor sys={sys} /></div>
    </section>
  );
}

function Waiting() {
  const { t, lang } = useLang();
  const q = useQuery({ queryKey: ["queue"], queryFn: () => api<InvoiceSummary[]>("/review-queue?limit=200"), refetchInterval: 5000 });
  const rows = q.data || [];
  return (
    <Sheet title={t("Waiting for a person", "মানুষের অপেক্ষায়")} meta={q.data ? bnNum(rows.length, lang) : undefined}
      right={rows.length > 6 ? <Link href="/review" className={linkCls}>{t("All of them", "সবগুলো")}</Link> : null}>
      {q.isLoading ? <p className="px-4 py-4 text-sm text-muted">{t("Loading", "লোড হচ্ছে")}</p>
        : q.isError ? <p className="px-4 py-4 text-sm text-failed">{t("Could not load the list.", "তালিকা লোড হয়নি।")} <button type="button" className="underline" onClick={() => q.refetch()}>{t("Try again", "আবার চেষ্টা")}</button></p>
        : rows.length === 0 ? <p className="px-4 py-4 text-sm text-ink2">{t("Nobody needs to look at anything. Every invoice passed its checks.", "কিছু দেখার দরকার নেই। সব ইনভয়েস যাচাই পাস করেছে।")}</p> : (
        <ul>
          {rows.slice(0, 6).map((i) => {
            const bad = (i.findings.critical || 0) + (i.findings.error || 0);
            return (
              <li key={i.id} className="border-b border-rule last:border-0">
                <Link href={`/invoices/${i.id}`} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 px-4 py-2.5 no-underline hover:bg-carbon">
                  <span className="truncate font-medium text-ink">{i.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</span>
                  <Money v={i.total} ccy={i.currency} className="text-right text-sm" />
                  <span className="num truncate text-xs text-muted">{i.invoice_number || t("no number", "নম্বর নেই")}</span>
                  <span className={clsx("text-right text-xs", bad ? "text-failed" : "text-review")}>
                    {bad ? t(`${bad} ${bad === 1 ? "error" : "errors"}`, `${bnNum(bad, lang)}টি ত্রুটি`) : t(`${i.findings.warning || 0} to check`, `${bnNum(i.findings.warning || 0, lang)}টি দেখার`)}
                  </span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Sheet>
  );
}

export default function Inbox() {
  const { t } = useLang();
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

  if (sys.data && sys.data.documents === 0 && rows.length === 0) return <Welcome sys={sys.data} />;

  return (
    <>
      <PageTitle title={t("Inbox", "ইনবক্স")} />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,380px)]">
        <div className="min-w-0 space-y-6">
          <div
            onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
            onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDrag(false); }}
            onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files); }}
            className={clsx("rounded-[4px] border border-dashed px-5 py-6 transition-colors sm:px-6", drag ? "border-cobalt bg-cobalt-wash" : "border-control bg-sheet")}
          >
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="min-w-0">
                <p className="text-base font-semibold">{drag ? t("Drop the files to read them", "পড়ার জন্য ফাইল ছেড়ে দিন") : t("Drop invoices here, or choose files", "ইনভয়েস এখানে ছেড়ে দিন, অথবা ফাইল বাছুন")}</p>
                <p className="mt-1 text-[13px] text-ink2" id="types">{t("PDF (up to about 1,000 pages), scans and photos (JPG, PNG, TIFF), Excel and CSV.", "PDF (প্রায় ১,০০০ পাতা পর্যন্ত), স্ক্যান আর ছবি (JPG, PNG, TIFF), Excel আর CSV।")}</p>
              </div>
              <Button onClick={() => input.current?.click()} pending={sending} aria-describedby="types">{sending ? t("Uploading", "আপলোড হচ্ছে") : t("Choose files", "ফাইল বাছুন")}</Button>
              <input ref={input} type="file" multiple hidden accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
                onChange={(e) => e.target.files && send(e.target.files)} />
            </div>
            <label className="mt-4 flex flex-wrap items-center gap-2 text-[13px] text-ink2">
              {t("A spreadsheet is", "স্প্রেডশিট হলো")}
              <select value={role} onChange={(e) => setRole(e.target.value)} className="h-8 rounded-[2px] border border-control bg-sheet px-2 text-[13px] text-ink max-sm:h-11">
                <option value="auto">{t("guessed from its headers", "হেডার দেখে বোঝা হবে")}</option>
                <option value="invoices">{t("a list of invoices", "ইনভয়েসের তালিকা")}</option>
                <option value="ledger">{t("payment records (a ledger)", "পেমেন্টের হিসাব (লেজার)")}</option>
                <option value="purchase_orders">{t("purchase orders", "ক্রয় আদেশ")}</option>
              </select>
            </label>
          </div>
          {err && <p className="text-sm text-failed" role="alert">{err}</p>}

          {rows.length > 0 && (
            <Sheet title={t("Just uploaded", "এইমাত্র আপলোড করা")}>
              <ul>{rows.map((r) => <UploadRow key={r.key} row={r} update={(u) => setRows((all) => all.map((x) => (x.key === r.key ? { ...x, ...u } : x)))} />)}</ul>
            </Sheet>
          )}
          {sys.data && <Extractor sys={sys.data} />}
        </div>
        <Waiting />
      </div>
    </>
  );
}
