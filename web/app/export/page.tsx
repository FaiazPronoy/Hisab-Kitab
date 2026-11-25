"use client";
import { useState } from "react";
import { Button, PageTitle, Sheet, inputCls, linkCls } from "@/components/ui";
import { raw } from "@/lib/api";
import { useLang } from "@/lib/i18n";

export default function Export() {
  const { t } = useLang();
  const [status, setStatus] = useState("all");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);

  const get = async (format: "csv" | "tally") => {
    setBusy(format);
    setMsg(null);
    try {
      const p = new URLSearchParams({ format, status });
      if (from) p.set("date_from", from);
      if (to) p.set("date_to", to);
      const r = await raw(`/exports/accounting?${p}`);
      const name = /filename="([^"]+)"/.exec(r.headers.get("Content-Disposition") || "")?.[1] || `export.${format === "csv" ? "csv" : "xml"}`;
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      a.click();
      URL.revokeObjectURL(url);
      const skipped = Number(r.headers.get("X-Skipped") || 0);
      if (format === "tally") {
        const n = Number(r.headers.get("X-Vouchers") || 0);
        setMsg({ text: t(`${n} ${n === 1 ? "invoice" : "invoices"} written as vouchers${skipped ? `; ${skipped} in another currency left out` : ""}.`,
          `${n}টি ইনভয়েস ভাউচার হিসেবে লেখা হয়েছে${skipped ? `; অন্য মুদ্রার ${skipped}টি বাদ` : ""}।`) });
      } else setMsg({ text: t(`${name} downloaded.`, `${name} ডাউনলোড হয়েছে।`) });
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageTitle title={t("Export to accounts", "হিসাবে তুলুন")} sub={t("Approved and paid invoices, as a spreadsheet or as Tally vouchers", "অনুমোদিত আর পরিশোধিত ইনভয়েস, স্প্রেডশিট বা Tally ভাউচার হিসেবে")} />
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        <Sheet className="p-5">
          <fieldset>
            <legend className="text-sm font-semibold">{t("Which invoices", "কোন ইনভয়েস")}</legend>
            <div className="mt-2 flex flex-wrap gap-x-6 gap-y-2 text-sm">
              {[["all", t("Approved and paid", "অনুমোদিত আর পরিশোধিত")], ["approved", t("Approved, not paid yet", "অনুমোদিত, এখনো পরিশোধ হয়নি")], ["paid", t("Paid", "পরিশোধিত")]].map(([v, l]) => (
                <label key={v} className="flex items-center gap-2 max-sm:min-h-11">
                  <input type="radio" name="status" checked={status === v} onChange={() => setStatus(v)} className="accent-[var(--color-ink)]" />{l}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="mt-5 flex flex-wrap gap-4">
            <label className="grid gap-1 text-sm text-ink2">{t("Invoice date from", "ইনভয়েসের তারিখ থেকে")}<input type="date" value={from} onChange={(e) => setFrom(e.target.value)} className={inputCls} /></label>
            <label className="grid gap-1 text-sm text-ink2">{t("to", "পর্যন্ত")}<input type="date" value={to} onChange={(e) => setTo(e.target.value)} className={inputCls} /></label>
          </div>
          <div className="mt-6 flex flex-wrap gap-3 border-t border-rule pt-5">
            <Button onClick={() => get("tally")} pending={busy === "tally"} disabled={!!busy}>{t("Download Tally vouchers", "Tally ভাউচার ডাউনলোড")}</Button>
            <Button variant="secondary" onClick={() => get("csv")} pending={busy === "csv"} disabled={!!busy}>{t("Download CSV", "CSV ডাউনলোড")}</Button>
          </div>
          {msg && <p className={`mt-4 text-sm ${msg.bad ? "text-failed" : "text-ink2"}`} role="status">{msg.text}</p>}
        </Sheet>
        <aside className="text-sm text-ink2">
          <h2 className="text-base font-semibold text-ink">{t("How it lands in Tally", "Tally-তে কীভাবে যায়")}</h2>
          <p className="mt-2">{t("Each approved invoice is a Purchase voucher: the supplier is credited with the total, Purchase Accounts with the amount before VAT, and Input VAT with the VAT. A paid invoice also gets a Payment voucher from the bank ledger.",
            "প্রতিটি অনুমোদিত ইনভয়েস একটি পারচেজ ভাউচার: সরবরাহকারীর খাতে মোট ক্রেডিট, Purchase Accounts-এ ভ্যাটের আগের অঙ্ক আর Input VAT-এ ভ্যাট ডেবিট। পরিশোধিত ইনভয়েসের জন্য ব্যাংক খাত থেকে একটি পেমেন্ট ভাউচারও হয়।")}</p>
          <p className="mt-2">{t("Import it with Gateway of Tally, Import, Vouchers. Only taka invoices go in; a foreign-currency voucher needs a rate the invoice does not carry.",
            "Gateway of Tally, Import, Vouchers দিয়ে ইমপোর্ট করুন। শুধু টাকার ইনভয়েস যায়; বিদেশি মুদ্রার ভাউচারে এমন একটি রেট লাগে যা ইনভয়েসে থাকে না।")}</p>
          <a className={`${linkCls} mt-3 inline-block`} href="https://github.com/FaiazPronoy/Hisab-Kitab/blob/main/docs/accounting-export.md" target="_blank" rel="noreferrer">{t("Full field mapping", "সব ঘরের মিল")}</a>
        </aside>
      </div>
      <AuditTrail />
    </>
  );
}

/** every change, approval, note and payment event for a period, as a CSV for an auditor */
function AuditTrail() {
  const { t } = useLang();
  const [f, setF] = useState({ date_from: "", date_to: "", supplier: "", person: "" });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const download = async () => {
    setBusy(true);
    setErr(null);
    try {
      const q = new URLSearchParams(Object.entries(f).filter(([, v]) => v.trim()) as [string, string][]).toString();
      const r = await raw(`/exports/audit.csv${q ? `?${q}` : ""}`);
      const url = URL.createObjectURL(await r.blob());
      const a = document.createElement("a");
      a.href = url;
      a.download = "audit-trail.csv";
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  };
  const field = (k: keyof typeof f, label: string, type = "text") => (
    <label className="text-[13px] text-ink2">{label}
      <input type={type} value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} className={`${inputCls} mt-1 block w-full`} />
    </label>
  );
  return (
    <Sheet title={t("Audit trail", "অডিট ট্রেইল")} className="mt-6">
      <div className="grid gap-3 px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
        {field("date_from", t("From", "থেকে"), "date")}
        {field("date_to", t("Until", "পর্যন্ত"), "date")}
        {field("supplier", t("Supplier name contains", "সরবরাহকারীর নামে আছে"))}
        {field("person", t("Person name contains", "ব্যক্তির নামে আছে"))}
        <div className="flex flex-wrap items-center gap-3 sm:col-span-2 lg:col-span-4">
          <Button variant="secondary" pending={busy} onClick={download}>{t("Download the audit trail", "অডিট ট্রেইল ডাউনলোড")}</Button>
          <span className="text-[13px] text-muted">{t("Changes, approvals, notes and payment events, oldest first.", "পরিবর্তন, অনুমোদন, নোট আর পেমেন্টের ঘটনা, পুরনোটা আগে।")}</span>
          {err && <p className="w-full text-sm text-failed" role="alert">{err}</p>}
        </div>
      </div>
    </Sheet>
  );
}
