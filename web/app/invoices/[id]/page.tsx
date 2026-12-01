"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { use, useEffect, useMemo, useState } from "react";
import { api, imageUrl, type Field, type Finding } from "@/lib/api";
import { Button, Confidence, Empty, ErrorNote, Loading, Money, Note, Sheet, Status, linkCls } from "@/components/ui";
import { errorText, fieldLabel, ruleText, statusLabel, useLang } from "@/lib/i18n";
import Notes from "@/components/Notes";
import RunRecord from "@/components/RunRecord";
import ThreeWay from "@/components/ThreeWay";
import { moneyText } from "@/lib/money";

const ORDER = ["invoice_number", "invoice_date", "due_date", "supplier_name", "customer_name", "po_number",
  "currency", "subtotal", "discount", "shipping", "tax", "total"];
const SEV_ORDER = ["critical", "error", "warning", "info"];
const MONEY = ["subtotal", "discount", "shipping", "tax", "total"];
const SEV_INK: Record<string, string> = { critical: "text-failed", error: "text-failed", warning: "text-review", info: "text-muted" };

/** the rubber stamp an AP clerk puts on an approved or paid invoice */
function Stamp({ paid, who, when }: { paid: boolean; who: string | null; when: string | null }) {
  const { t } = useLang();
  return (
    <div aria-hidden className={clsx("pointer-events-none absolute top-[46%] right-[9%] z-10 rotate-[-7deg] rounded-[4px] border-[3px] px-3 py-1.5 text-center leading-tight mix-blend-multiply",
      paid ? "border-ink text-ink" : "border-passed text-passed")} style={{ opacity: 0.82 }}>
      <span className="block text-[20px] font-bold tracking-[0.08em]">{paid ? t("PAID", "পরিশোধিত") : t("APPROVED", "অনুমোদিত")}</span>
      {who && <span className="num block text-[11px]">{who}{when ? `, ${new Date(when).toLocaleDateString()}` : ""}</span>}
    </div>
  );
}

export default function Workstation({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { t, lang } = useLang();
  const label = (k: string) => fieldLabel(k, lang);
  const router = useRouter();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["inv", id], queryFn: () => api<any>(`/invoices/${id}`) });
  const inv = q.data;
  const [picked, setPage] = useState<number | null>(null);
  // the invoice's first page until another is picked; worked out here, so an invoice already in the cache shows its page at once
  const page = picked ?? (inv ? inv.page_start || 1 : null);
  const [focus, setFocus] = useState<string | null>(null);
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [findings, setFindings] = useState<Finding[] | null>(null);
  const [saving, setSaving] = useState<"save" | "approve" | null>(null);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  // the money field being typed in shows its raw value; every other one is grouped like the page
  const [typing, setTyping] = useState<string | null>(null);

  useEffect(() => { setEdits({}); setFindings(null); setFocus(null); setPage(null); setMsg(null); }, [id]);

  const fields: Record<string, Field> = inv?.fields || {};
  const boxes = useMemo(() => {
    const out: { key: string; bbox: number[] }[] = [];
    for (const [k, f] of Object.entries(fields)) if (f.bbox && f.page === page) out.push({ key: k, bbox: f.bbox });
    if (inv?.bank_evidence?.bbox && inv.bank_evidence.page === page) out.push({ key: "bank_account", bbox: inv.bank_evidence.bbox });
    if (inv?.bin_evidence?.bbox && inv.bin_evidence.page === page) out.push({ key: "supplier_bin", bbox: inv.bin_evidence.bbox });
    (inv?.line_items || []).forEach((li: any, i: number) => {
      if (li.evidence?.bbox && li.evidence.page === page) out.push({ key: `line_items[${i}]`, bbox: li.evidence.bbox });
    });
    return out;
  }, [fields, inv, page]);

  const dirty = Object.keys(edits).length > 0;

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const save = async () => {
    const corrections = Object.entries(edits).map(([field, value]) => ({ field, value: value === "" ? null : value, reason: "review" }));
    if (!corrections.length || saving) return;
    setSaving("save");
    setMsg(null);
    try {
      const r = await api<any>(`/invoices/${id}`, { method: "PATCH", body: JSON.stringify({ corrections, version: inv.version }) });
      setFindings(r.findings);
      setEdits({});
      await qc.invalidateQueries({ queryKey: ["inv", id] });
      const learned = (r.learned || []).length ? t(" The label is remembered for this supplier's next invoice.", " লেবেলটি এই সরবরাহকারীর পরের ইনভয়েসের জন্য মনে রাখা হলো।") : "";
      setMsg({ text: (r.status === "auto_validated" ? t("Saved. Every check passes.", "সংরক্ষিত। সব যাচাই পাস।") : t("Saved. Some checks still need a look.", "সংরক্ষিত। কিছু যাচাই এখনো দেখা দরকার।")) + learned });
    } catch (e: any) {
      setMsg({ text: errorText(e.message, lang), bad: true });
    } finally {
      setSaving(null);
    }
  };

  const approve = async () => {
    if (dirty || saving) return;
    setSaving("approve");
    setMsg(null);
    try {
      const r = await api<any>(`/invoices/${id}/approve`, { method: "POST", body: JSON.stringify({ version: inv.version }) });
      qc.invalidateQueries({ queryKey: ["queue"] });
      qc.invalidateQueries({ queryKey: ["metrics"] });
      if (r.status === "waiting") {
        await qc.invalidateQueries({ queryKey: ["inv", id] });
        setMsg({ text: t(`Your approval is step ${r.step} of ${r.of}. It now needs ${r.waiting_for}.`, `আপনার অনুমোদন ${r.of}-এর মধ্যে ${r.step} নম্বর ধাপ। এখন দরকার ${r.waiting_for}।`) });
      } else if (r.next_invoice_id) router.push(`/invoices/${r.next_invoice_id}`);
      else { await qc.invalidateQueries({ queryKey: ["inv", id] }); setMsg({ text: t("Approved. Nothing else is waiting.", "অনুমোদিত। আর কিছু অপেক্ষায় নেই।") }); }
    } catch (e: any) {
      setMsg({ text: errorText(e.message, lang), bad: true });
    } finally {
      setSaving(null);
    }
  };

  const next = async () => {
    try {
      const queue = await api<any[]>("/review-queue?limit=50");
      const nxt = queue.find((x) => x.id !== id);
      if (nxt) router.push(`/invoices/${nxt.id}`);
      else setMsg({ text: t("No other invoice is waiting.", "আর কোনো ইনভয়েস অপেক্ষায় নেই।") });
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    }
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); save(); }
      if ((e.ctrlKey || e.metaKey) && e.key === "Enter") { e.preventDefault(); approve(); }
      if (e.altKey && e.key === "ArrowRight") { e.preventDefault(); next(); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  const back = <Link href="/review" className={clsx(linkCls, "mb-3 inline-block text-sm")}>{t("Back to the review list", "রিভিউ তালিকায় ফিরুন")}</Link>;
  if (q.isLoading) return <>{back}<Loading rows={8} /></>;
  if (q.isError && !inv) return <>{back}<ErrorNote retry={() => q.refetch()}>{t("Could not load this invoice.", "ইনভয়েসটি লোড হয়নি।")} {(q.error as Error).message}</ErrorNote></>;
  if (!inv) return <>{back}<Sheet><Empty>{t("Invoice not found.", "ইনভয়েস পাওয়া যায়নি।")}</Empty></Sheet></>;

  const shown: Finding[] = (findings ?? inv.findings_list).slice().sort((a: Finding, b: Finding) => SEV_ORDER.indexOf(a.severity) - SEV_ORDER.indexOf(b.severity));
  const pages: number[] = inv.page_start ? Array.from({ length: inv.page_end - inv.page_start + 1 }, (_, i) => inv.page_start + i) : [];
  const pick = (key: string, f?: { page?: number | null }) => { setFocus(key); if (f?.page) setPage(f.page); };
  const status = inv.paid ? "paid" : inv.status;

  const row = (key: string, children: React.ReactNode) => (
    <div key={key} className={clsx("grid grid-cols-1 gap-x-3 gap-y-1 border-b border-rule px-4 py-2.5 last:border-0 sm:grid-cols-[8.5rem_minmax(0,1fr)]", focus === key && "bg-cobalt-wash")}>{children}</div>
  );
  const fieldInput = "h-9 w-full min-w-0 rounded-[2px] border bg-sheet px-2.5 text-sm placeholder:text-muted focus:outline-none focus:ring-2 max-sm:h-11";
  const edited = (k: string) => edits[k] !== undefined ? "border-cobalt ring-1 ring-cobalt/30" : "border-control focus:border-cobalt focus:ring-cobalt/20";

  return (
    <>
      {back}
      <div className="mb-5 flex flex-wrap items-end gap-x-6 gap-y-3">
        <div className="min-w-0 basis-full sm:basis-0 sm:flex-1">
          <h1 className="text-[26px] font-semibold tracking-[-0.02em]">{inv.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</h1>
          <p className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1 text-sm text-ink2">
            <span className="num text-ink">{inv.invoice_number || t("no number", "নম্বর নেই")}</span>
            {inv.total && <Money v={inv.total} ccy={inv.currency} className="text-ink" />}
            <span>{inv.filename || t("file", "ফাইল")}{pages.length ? t(`, page ${pages[0]}${pages.length > 1 ? ` to ${pages[pages.length - 1]}` : ""}`, `, পাতা ${pages[0]}${pages.length > 1 ? ` থেকে ${pages[pages.length - 1]}` : ""}`) : ""}</span>
            {inv.supplier_key && <Link href={`/suppliers/${encodeURIComponent(inv.supplier_key)}`} className={linkCls}>{t("Supplier file", "সরবরাহকারীর ফাইল")}</Link>}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Status value={status} className="text-base" />
          <Button variant="secondary" onClick={next} title="Alt + Right arrow">{t("Next invoice", "পরের ইনভয়েস")}</Button>
        </div>
      </div>

      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
        <section aria-label={t("Page of the file", "ফাইলের পাতা")} className="rounded-[4px] border border-rule bg-manila p-3 lg:sticky lg:top-6">
          <div className="mb-2 flex flex-wrap items-center gap-1.5 text-sm">
            {pages.length > 0 ? pages.map((n) => (
              <button key={n} type="button" onClick={() => setPage(n)} aria-pressed={n === page}
                className={clsx("num h-8 min-w-10 rounded-[2px] border px-2 text-[13px] max-sm:h-11", n === page ? "border-ink bg-ink text-on-ink" : "border-control bg-sheet text-ink hover:bg-carbon")}>
                {t(`p${n}`, `পা${n}`)}
              </button>
            )) : <span className="text-ink2">{t("From sheet", "শিট থেকে")} {inv.sheet_name}{inv.row_index ? t(`, row ${inv.row_index}`, `, সারি ${inv.row_index}`) : ""}</span>}
            {boxes.length > 0 && <span className="ml-auto text-xs text-muted">{t(`${boxes.length} values marked on this page`, `এই পাতায় ${boxes.length}টি মান চিহ্নিত`)}</span>}
          </div>
          {page && pages.length > 0 ? (
            <div className="paper relative overflow-hidden rounded-[2px] bg-white">
              {(inv.status === "approved" || inv.paid) && <Stamp paid={!!inv.paid} who={inv.approved_by} when={inv.approved_at} />}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={imageUrl(inv.document_id, page)} alt={t(`Page ${page} of ${inv.filename || "the file"}`, `${inv.filename || "ফাইলের"} পাতা ${page}`)} className="block w-full" />
              <svg viewBox="0 0 1 1" preserveAspectRatio="none" className="pointer-events-none absolute inset-0 h-full w-full">
                {boxes.map((b) => {
                  const on = focus === b.key || (focus?.startsWith(b.key + ".") ?? false);
                  return (
                    <rect key={on ? `${b.key}-on` : b.key} x={b.bbox[0] - 0.004} y={b.bbox[1] - 0.003} width={b.bbox[2] - b.bbox[0] + 0.008} height={b.bbox[3] - b.bbox[1] + 0.006}
                      className={clsx("pointer-events-auto cursor-pointer", on && "hk-evidence")} onMouseEnter={() => setFocus(b.key)}
                      fill={on ? "rgba(31,79,184,0.12)" : "transparent"} stroke={on ? "#1f4fb8" : "rgba(31,79,184,0.35)"}
                      strokeWidth={on ? 0.0032 : 0.0012} vectorEffect="non-scaling-stroke" style={{ strokeWidth: on ? 2 : 1 }} />
                  );
                })}
              </svg>
            </div>
          ) : <p className="rounded-[4px] border border-rule bg-sheet px-4 py-6 text-sm text-ink2">{t("Spreadsheet rows have no page image. The values come straight from the cells.", "স্প্রেডশিটের সারির কোনো পাতার ছবি নেই। মানগুলো সরাসরি ঘর থেকে এসেছে।")}</p>}
        </section>

        <section aria-label={t("Values read", "পড়া মান")} className="min-w-0 space-y-4">
          {/* the actions sit above the values, never floating over them, at every width */}
          <div className="flex flex-wrap items-center gap-3 rounded-[4px] border border-rule bg-sheet px-4 py-3">
            <Button onClick={save} disabled={!dirty || !!saving} pending={saving === "save"} title="Ctrl + S">{t("Save changes", "পরিবর্তন সংরক্ষণ")}</Button>
            <Button variant="secondary" onClick={approve} disabled={dirty || !!saving || inv.status === "approved"} pending={saving === "approve"} title="Ctrl + Enter">{t("Approve", "অনুমোদন")}</Button>
            <span className="hidden text-xs text-muted xl:inline">{t("Ctrl + S saves, Ctrl + Enter approves", "Ctrl + S সংরক্ষণ, Ctrl + Enter অনুমোদন")}</span>
            {msg && <span className={clsx("w-full text-sm sm:w-auto", msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</span>}
          </div>
          {inv.payment_batch_id &&<Note>{t("This invoice is in a payment file, so it can no longer be changed.", "ইনভয়েসটি পেমেন্ট ফাইলে আছে, তাই আর বদলানো যাবে না।")}</Note>}
          {inv.approved_by && inv.status === "approved" && <Note tone="good">{t("Approved by", "অনুমোদন করেছেন")} {inv.approved_by}{inv.approved_at ? `, ${new Date(inv.approved_at).toLocaleString()}` : ""}.</Note>}
          {inv.document_role === "ledger" && <Note>{t("A row of a payment ledger. It is only used to match payments, never approved.", "পেমেন্ট লেজারের একটি সারি। শুধু পেমেন্ট মেলাতে লাগে, অনুমোদন হয় না।")}</Note>}
          {inv.document_role === "purchase_orders" && <Note>{t("A purchase order. Invoices that cite it are checked against its supplier and amount.", "একটি ক্রয় আদেশ। যে ইনভয়েস এটা উল্লেখ করে, তার সরবরাহকারী আর টাকা এর সাথে মেলানো হয়।")}</Note>}
          {inv.flags?.includes("memory_used") && <Note tone="pen">{t("Some values were found with labels learned from earlier fixes for this supplier. They say \"learned\".", "এই সরবরাহকারীর আগের সংশোধন থেকে শেখা লেবেল দিয়ে কিছু মান পাওয়া গেছে। সেগুলোতে \"শেখা\" লেখা।")}</Note>}
          {inv.flags?.includes("vision_used") && <Note tone="warn">{t("Some values were read from the page image, so there is no box to show.", "কিছু মান পাতার ছবি থেকে পড়া, তাই দেখানোর মতো বাক্স নেই।")}</Note>}
          {inv.flags?.includes("mushak_6_3") && <Note>{t("A Mushak 6.3 VAT invoice: the seller's BIN and a Bangladesh VAT rate are checked.", "মূসক-৬.৩ ভ্যাট চালান: বিক্রেতার BIN আর বাংলাদেশের ভ্যাট হার যাচাই করা হয়।")}</Note>}

          <Sheet title={t("Checks", "যাচাই")} meta={shown.length ? t(`${shown.length} found`, `${shown.length}টি পাওয়া গেছে`) : undefined}>
            {shown.length > 0 ? (
              <ul>
                {shown.map((f, k) => (
                  <li key={k} className="flex items-start border-b border-rule last:border-0">
                    <button type="button" disabled={!f.field} onClick={() => f.field && pick(f.field, f.field === "bank_account" ? inv.bank_evidence : fields[f.field])}
                      className={clsx("min-w-0 flex-1 px-4 py-2.5 text-left text-sm enabled:hover:bg-carbon", f.field && focus === f.field && "bg-cobalt-wash")}>
                      <span className="flex flex-wrap items-baseline gap-x-2">
                        <span className={clsx("text-xs font-semibold first-letter:uppercase", SEV_INK[f.severity])}>{statusLabel(f.severity, lang)}</span>
                        <span className="num text-xs text-muted">{f.rule_code}</span>
                      </span>
                      <span className="mt-0.5 block text-ink">{ruleText(f.rule_code, f.message, lang)}</span>
                      {f.expected && f.actual && <span className="block text-[13px] text-ink2">{t("Should be", "হওয়া উচিত")} <span className="num text-ink">{f.expected}</span>, {t("found", "পাওয়া গেছে")} <span className="num text-ink">{f.actual}</span>.</span>}
                      {!f.expected && f.actual && <span className="block text-[13px] text-ink2">{t("Value", "মান")}: <span className="num text-ink">{f.actual}</span>.</span>}
                    </button>
                    {f.rule_code.startsWith("DUP_") && f.related_invoice_id && (
                      <Link href={`/compare?left=${id}&right=${f.related_invoice_id}`} className="mt-2.5 mr-3 shrink-0 rounded-[2px] border border-control px-2.5 py-1 text-xs font-medium text-ink no-underline hover:bg-carbon">{t("Compare", "তুলনা")}</Link>
                    )}
                  </li>
                ))}
              </ul>
            ) : <p className="px-4 py-3 text-sm font-medium text-passed">{t("Every check passes.", "সব যাচাই পাস।")}</p>}
          </Sheet>

          <Sheet title={t("Values read from the invoice", "ইনভয়েস থেকে পড়া মান")}>
            {row("bank_account", <>
              <label htmlFor="f-bank_account" className="text-[13px] text-ink2 sm:pt-2">{t("Pay to account", "যে অ্যাকাউন্টে টাকা যাবে")}</label>
              <div className="min-w-0">
                <input id="f-bank_account" value={edits.bank_account ?? inv.bank_account ?? ""} spellCheck={false} autoComplete="off"
                  onFocus={() => pick("bank_account", inv.bank_evidence)}
                  onChange={(e) => setEdits({ ...edits, bank_account: e.target.value })} placeholder={t("Not on the page", "পাতায় নেই")}
                  className={clsx(fieldInput, "num placeholder:font-sans", edited("bank_account"))} />
                {inv.bank_evidence?.quote && <p className="num mt-1 truncate text-xs text-cobalt">&ldquo;{inv.bank_evidence.quote}&rdquo; {inv.bank_evidence.line_id}</p>}
              </div>
            </>)}
            {(inv.supplier_bin || inv.flags?.includes("mushak_6_3") || inv.currency === "BDT") && row("supplier_bin", <>
              <label htmlFor="f-supplier_bin" className="text-[13px] text-ink2 sm:pt-2">{label("supplier_bin")}</label>
              <div className="min-w-0">
                <input id="f-supplier_bin" value={edits.supplier_bin ?? inv.supplier_bin ?? ""} spellCheck={false} autoComplete="off" inputMode="numeric"
                  onFocus={() => pick("supplier_bin", inv.bin_evidence)}
                  onChange={(e) => setEdits({ ...edits, supplier_bin: e.target.value })} placeholder={t("Not on the page", "পাতায় নেই")}
                  className={clsx(fieldInput, "num placeholder:font-sans", edited("supplier_bin"))} />
                {inv.bin_evidence?.quote && <p className="num mt-1 truncate text-xs text-cobalt">&ldquo;{inv.bin_evidence.quote}&rdquo; {inv.bin_evidence.line_id}</p>}
              </div>
            </>)}
            {ORDER.map((k) => {
              const f = fields[k];
              if (!f) return null;
              const raw = edits[k] ?? f.value ?? "";
              const val = MONEY.includes(k) && typing !== k && raw ? moneyText(raw, inv.currency) : raw;
              return row(k, <>
                <label htmlFor={`f-${k}`} className="text-[13px] text-ink2 sm:pt-2">{label(k)}</label>
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <input id={`f-${k}`} value={val} onFocus={() => { setTyping(k); pick(k, f); }} onBlur={() => setTyping(null)}
                      onChange={(e) => setEdits({ ...edits, [k]: e.target.value })}
                      placeholder={f.null_reason ? t("Not on the page", "পাতায় নেই") : ""} spellCheck={false} autoComplete="off" inputMode={MONEY.includes(k) ? "decimal" : undefined}
                      className={clsx(fieldInput, MONEY.includes(k) && "num text-right placeholder:font-sans", edited(k))} />
                    <Confidence c={f.confidence} reason={f.value ? null : f.null_reason} source={f.source} />
                  </div>
                  {f.quote && <p className="num mt-1 truncate text-xs text-cobalt" title={f.quote}>&ldquo;{f.quote}&rdquo;{f.line_id && <span> {f.line_id}</span>}{!f.bbox && f.source === "vision" && <span className="font-sans text-muted">{t(", no box to show", ", দেখানোর বাক্স নেই")}</span>}</p>}
                </div>
              </>);
            })}
          </Sheet>

          <Sheet title={t("Lines", "লাইন")} meta={String(inv.line_items.length)}>
            {inv.line_items.length === 0 ? <p className="px-4 py-3 text-sm text-ink2">{t("No lines were read.", "কোনো লাইন পড়া যায়নি।")}</p> : (
              <div className="overflow-x-auto">
                <table className="tbl min-w-[30rem] text-sm">
                  <thead><tr><th>{t("Item", "পণ্য")}</th><th className="r w-20">{t("Qty", "পরিমাণ")}</th><th className="r w-28">{t("Price", "দাম")}</th><th className="r w-28">{t("Amount", "মোট")}</th></tr></thead>
                  <tbody>
                    {inv.line_items.map((li: any, i: number) => (
                      <tr key={i} className={clsx(focus === `line_items[${i}]` && "[&>td]:bg-cobalt-wash")}>
                        {(["description", "quantity", "unit_price", "amount"] as const).map((c) => {
                          const key = `line_items[${li.idx}].${c}`;
                          const cellRaw = edits[key] ?? li[c] ?? "";
                          const isMoney = c === "unit_price" || c === "amount";
                          return (
                            <td key={c} className="!px-1.5 !py-1">
                              <input aria-label={t(`${c.replace("_", " ")} on line ${i + 1}`, `লাইন ${i + 1}: ${c.replace("_", " ")}`)}
                                value={isMoney && typing !== key && cellRaw ? moneyText(cellRaw, inv.currency) : cellRaw}
                                onFocus={() => { setTyping(key); pick(`line_items[${i}]`, li.evidence); }} onBlur={() => setTyping(null)}
                                onChange={(e) => setEdits({ ...edits, [key]: e.target.value })}
                                className={clsx("h-8 w-full rounded-[2px] border bg-transparent px-1.5 focus:border-cobalt focus:outline-none", c !== "description" && "num text-right",
                                  !li.evidence?.verified && "text-review",
                                  edits[key] !== undefined ? "border-cobalt" : "border-transparent hover:border-rule")} />
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Sheet>

          {inv.po_number && <ThreeWay invoiceId={id} currency={inv.currency} />}

          <Notes invoiceId={id} />

          <RunRecord run={inv.run_record} />

          <details className="paper rounded-[4px]">
            <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">{t("Change history", "পরিবর্তনের ইতিহাস")} <span className="num ml-1 font-normal text-muted">{inv.corrections.length}</span></summary>
            {inv.corrections.length === 0 ? <p className="border-t border-rule px-4 py-3 text-sm text-ink2">{t("No changes yet.", "এখনো কোনো পরিবর্তন নেই।")}</p> : (
              <ol className="border-t border-rule">{inv.corrections.map((c: any, k: number) => (
                <li key={k} className="border-b border-rule px-4 py-2.5 text-sm last:border-0">
                  <span className="text-ink2">{label(c.field)}</span>{" "}
                  <s className="num text-muted">{c.old_value ?? t("empty", "খালি")}</s> {t("to", "থেকে")} <b className="num font-medium">{c.new_value ?? t("empty", "খালি")}</b>
                  <span className="block text-xs text-muted">{c.corrected_by}, {new Date(c.created_at).toLocaleString()}</span>
                </li>
              ))}</ol>
            )}
          </details>
        </section>
      </div>
    </>
  );
}
