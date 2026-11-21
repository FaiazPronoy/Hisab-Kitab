"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Button, ErrorNote, Loading, Money, PageTitle, Sheet, Status, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { bnNum, useLang } from "@/lib/i18n";

type Row = { id: string; supplier_name: string | null; invoice_number: string | null; total: string | null; currency: string | null;
  status: string; due_date: string | null; days: number | null; run: { id: string; name: string } | null };
type Group = { invoices: Row[]; totals: Record<string, string> };
type Payables = { today: string; overdue: Group; this_week: Group; later: Group; no_due_date: Group };

const GROUPS = [
  { key: "overdue", label: ["Overdue", "মেয়াদ পেরিয়েছে"], ink: "text-failed" },
  { key: "this_week", label: ["Due in the next seven days", "আগামী সাত দিনে শেষ তারিখ"], ink: "text-review" },
  { key: "later", label: ["Due later", "পরে শেষ তারিখ"], ink: "text-ink" },
  { key: "no_due_date", label: ["No due date printed", "শেষ তারিখ ছাপা নেই"], ink: "text-ink2" },
] as const;

const plus = (d: number) => {
  const x = new Date();
  x.setDate(x.getDate() + d);
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, "0")}-${String(x.getDate()).padStart(2, "0")}`;
};

function When({ r }: { r: Row }) {
  const { t, lang } = useLang();
  if (r.days == null) return <span className="text-muted">-</span>;
  const n = Math.abs(r.days);
  if (r.days < 0) return <span className="text-failed">{t(`${n} ${n === 1 ? "day" : "days"} late`, `${bnNum(n, lang)} দিন দেরি`)}</span>;
  if (r.days === 0) return <span className="text-review">{t("today", "আজ")}</span>;
  return <span className="text-ink2">{t(`in ${n} ${n === 1 ? "day" : "days"}`, `${bnNum(n, lang)} দিন পর`)}</span>;
}

export default function Due() {
  const { t, lang } = useLang();
  const router = useRouter();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["payables"], queryFn: () => api<Payables>("/payables") });
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [when, setWhen] = useState(plus(2));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const toggle = (id: string) => setPicked((p) => { const n = new Set(p); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const plan = async () => {
    setBusy(true);
    setErr(null);
    try {
      const run = await api<any>("/payment-runs", { method: "POST", body: JSON.stringify({ planned_date: when, invoice_ids: [...picked] }) });
      qc.invalidateQueries({ queryKey: ["payables"] });
      router.push(`/payments?run=${run.id}`);
    } catch (e: any) {
      setErr(e.message);
      setBusy(false);
    }
  };

  const head = <PageTitle title={t("What is due", "কী বাকি")} sub={t("Every unpaid invoice by its due date. Tick approved ones to plan a payment run", "শেষ তারিখ অনুযায়ী সব অপরিশোধিত ইনভয়েস। অনুমোদিতগুলো বেছে পেমেন্ট রান পরিকল্পনা করুন")} />;
  if (q.isLoading) return <>{head}<Loading rows={6} /></>;
  if (q.isError || !q.data) return <>{head}<ErrorNote retry={() => q.refetch()}>{t("What is due did not load.", "বাকির তালিকা লোড হয়নি।")}</ErrorNote></>;
  const d = q.data;
  const all = GROUPS.flatMap((g) => d[g.key].invoices);

  return (
    <>
      {head}
      {/* the money the team owes, one line per question, before the detail */}
      <Sheet className="mb-6">
        <table className="tbl text-sm">
          <thead><tr><th>{t("When", "কখন")}</th><th className="r">{t("Invoices", "ইনভয়েস")}</th><th className="r">{t("Amount", "টাকা")}</th></tr></thead>
          <tbody>
            {GROUPS.map((g) => (
              <tr key={g.key}>
                <td><a href={`#${g.key}`} className={clsx("font-medium no-underline hover:underline", g.ink)}>{t(g.label[0], g.label[1])}</a></td>
                <td className="r num">{bnNum(d[g.key].invoices.length, lang)}</td>
                <td className="r">{Object.keys(d[g.key].totals).length ? Object.entries(d[g.key].totals).map(([c, v]) => <div key={c}><Money v={v} ccy={c} /></div>) : <span className="text-muted">-</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Sheet>

      {all.length === 0 ? <p className="text-sm text-ink2">{t("Nothing is unpaid.", "কিছুই অপরিশোধিত নেই।")}</p> : GROUPS.map((g) => d[g.key].invoices.length > 0 && (
        <Sheet key={g.key} id={g.key} className="mb-8" tab={<span className={g.ink}>{t(g.label[0], g.label[1])}</span>} meta={bnNum(d[g.key].invoices.length, lang)}>
          <div className="overflow-x-auto">
            <table className="tbl min-w-[40rem] text-sm">
              <thead><tr><th className="w-10"><span className="sr-only">{t("Choose", "বাছুন")}</span></th><th>{t("Supplier", "সরবরাহকারী")}</th><th>{t("Due", "শেষ তারিখ")}</th><th className="r">{t("Total", "মোট")}</th><th>{t("Status", "অবস্থা")}</th></tr></thead>
              <tbody>
                {d[g.key].invoices.map((r) => {
                  const can = r.status === "approved" && !r.run;
                  return (
                    <tr key={r.id}>
                      <td>{can && <input type="checkbox" checked={picked.has(r.id)} onChange={() => toggle(r.id)} aria-label={t(`Add ${r.supplier_name} to the run`, `${r.supplier_name} রানে যোগ করুন`)} />}</td>
                      <td>
                        <Link href={`/invoices/${r.id}`} className="font-medium text-ink underline-offset-4 hover:text-cobalt hover:underline">{r.supplier_name || t("Unknown supplier", "অজানা সরবরাহকারী")}</Link>
                        <span className="num ml-2 text-xs text-muted">{r.invoice_number}</span>
                      </td>
                      <td className="whitespace-nowrap"><span className="num text-[13px]">{r.due_date || ""}</span> <span className="text-[13px]"><When r={r} /></span></td>
                      <td className="r"><Money v={r.total} ccy={r.currency} /></td>
                      <td>{r.run ? <Link href={`/payments?run=${r.run.id}`} className="text-[13px] text-cobalt underline-offset-4 hover:underline">{t("in", "রানে")} {r.run.name}</Link> : <Status value={r.status} />}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Sheet>
      ))}

      {picked.size > 0 && (
        <div className="sticky bottom-3 z-10 flex flex-wrap items-center gap-3 rounded-[4px] border border-rule bg-sheet px-4 py-3 shadow-[0_8px_24px_rgba(36,33,28,0.12)]">
          <span className="text-sm font-medium">{t(`${picked.size} chosen`, `${bnNum(picked.size, lang)}টি বাছা`)}</span>
          <label className="flex items-center gap-2 text-sm text-ink2">{t("Pay on", "পরিশোধের তারিখ")}
            <input type="date" value={when} min={plus(0)} onChange={(e) => setWhen(e.target.value)} className={inputCls} />
          </label>
          <Button onClick={plan} pending={busy}>{t("Plan the payment run", "পেমেন্ট রান পরিকল্পনা করুন")}</Button>
          <button type="button" className="text-sm text-cobalt underline-offset-4 hover:underline" onClick={() => setPicked(new Set())}>{t("Clear", "মুছুন")}</button>
          {err && <p className="w-full text-sm text-failed" role="alert">{err}</p>}
        </div>
      )}
    </>
  );
}
