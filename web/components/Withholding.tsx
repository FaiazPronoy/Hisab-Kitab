"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useEffect, useState } from "react";
import { useSession } from "@/components/Shell";
import { Button, Sheet, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Rate = { code: string; rate: string; label: string };
type Setting = { vds_code: string | null; tds_code: string | null; has_psr: boolean; set_by: string | null };

const pct = (r: string) => `${(Number(r) * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })}%`;

/** which VDS and TDS category a supplier is in; taka payments to it are paid net */
export default function Withholding({ supplierKey }: { supplierKey: string }) {
  const session = useSession();
  const { t } = useLang();
  const qc = useQueryClient();
  const rates = useQuery({ queryKey: ["withholding-rates"], queryFn: () => api<{ vds: Rate[]; tds: Rate[] }>("/withholding/rates") });
  const current = useQuery({ queryKey: ["withholding", supplierKey], queryFn: () => api<Setting>(`/suppliers/${encodeURIComponent(supplierKey)}/withholding`) });
  const [form, setForm] = useState<Setting>({ vds_code: null, tds_code: null, has_psr: true, set_by: null });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  useEffect(() => { if (current.data) setForm(current.data); }, [current.data]);
  const save = async () => {
    setBusy(true);
    setMsg(null);
    try {
      await api(`/suppliers/${encodeURIComponent(supplierKey)}/withholding`, { method: "PUT",
        body: JSON.stringify({ vds_code: form.vds_code || null, tds_code: form.tds_code || null, has_psr: form.has_psr }) });
      qc.invalidateQueries({ queryKey: ["withholding", supplierKey] });
      setMsg({ text: t("Saved. Taka payments to this supplier are paid net from the next bank file.", "সংরক্ষিত। পরের ব্যাংক ফাইল থেকে এই সরবরাহকারীকে টাকায় নিট পরিশোধ হবে।") });
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    } finally {
      setBusy(false);
    }
  };
  const pick = (kind: "vds" | "tds", label: string) => (
    <label className="text-[13px] text-ink2">{label}
      <select value={(kind === "vds" ? form.vds_code : form.tds_code) || ""} className={clsx(inputCls, "mt-1 block w-full")}
        onChange={(e) => setForm({ ...form, [kind === "vds" ? "vds_code" : "tds_code"]: e.target.value || null })}>
        <option value="">{t("Not set", "ঠিক করা হয়নি")}</option>
        {(rates.data?.[kind] || []).map((r) => <option key={r.code} value={r.code}>{r.label}, {pct(r.rate)}</option>)}
      </select>
    </label>
  );
  return (
    <Sheet title={t("Tax deducted on payment", "পরিশোধে কর্তন")}>
      <div className="space-y-3 px-4 py-4">
        {pick("vds", t("VAT deducted at source (VDS)", "উৎসে ভ্যাট কর্তন (ভিডিএস)"))}
        {pick("tds", t("Tax deducted at source (TDS)", "উৎসে কর কর্তন (টিডিএস)"))}
        <label className="flex items-center gap-2 text-[13px] text-ink2">
          <input type="checkbox" checked={form.has_psr} onChange={(e) => setForm({ ...form, has_psr: e.target.checked })} />
          {t("Proof of return submission (PSR) seen", "রিটার্ন জমার প্রমাণ (পিএসআর) দেখা হয়েছে")}
        </label>
        <div className="flex flex-wrap items-center gap-3">
          <Button variant="secondary" pending={busy} disabled={session?.role !== "approver"} title={session?.role !== "approver" ? t("An approver sets this", "অনুমোদনকারী এটি ঠিক করেন") : undefined} onClick={save}>{t("Save", "সংরক্ষণ")}</Button>
          {msg && <span className={clsx("text-[13px]", msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</span>}
        </div>
        <details className="text-[13px] text-muted">
          <summary className="cursor-pointer text-cobalt">{t("What is this?", "এটা কী?")}</summary>
          <p className="mt-1 max-w-prose">{t("The rates are demo values from config/withholding.yaml: VDS from SRO 240-AIN/2021/163-Mushak, TDS from a 2026 tax summary. Check the current NBR order before paying a real supplier. Only taka payments are withheld.",
            "হারগুলো config/withholding.yaml-এর ডেমো মান: ভিডিএস এসআরও ২৪০-আইন/২০২১/১৬৩-মূসক থেকে, টিডিএস ২০২৬ সালের একটি কর সারসংক্ষেপ থেকে। আসল সরবরাহকারীকে পরিশোধের আগে এনবিআরের বর্তমান আদেশ দেখে নিন। শুধু টাকার পরিশোধে কর্তন হয়।")}</p>
        </details>
      </div>
    </Sheet>
  );
}
