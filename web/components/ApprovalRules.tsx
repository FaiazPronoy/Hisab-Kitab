"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useState } from "react";
import { Button, Empty, Money, Sheet, inputCls } from "@/components/ui";
import { api, raw } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Person = { id: number; name: string; role: string };
type Rule = { id: number; name: string; priority: number; active: boolean; amount_from: string; amount_below: string | null; currency: string | null;
  supplier_norm: string | null; step1_role: string | null; step1_user_id: number | null; step2_role: string | null; step2_user_id: number | null };
type Delegation = { id: number; from_user_id: number; to_user_id: number; starts_on: string; ends_on: string };

/** who approves what, set by an admin; the fixed limit and four eyes still apply on top */
export default function ApprovalRules({ people }: { people: Person[] }) {
  const { t } = useLang();
  const qc = useQueryClient();
  const rules = useQuery({ queryKey: ["approval-rules"], queryFn: () => api<Rule[]>("/approval-rules") });
  const delegations = useQuery({ queryKey: ["delegations"], queryFn: () => api<Delegation[]>("/delegations") });
  const name = (id: number | null) => people.find((p) => p.id === id)?.name || "-";
  const who = (role: string | null, id: number | null) => (id ? name(id) : role === "approver" ? t("an approver", "একজন অনুমোদনকারী") : role ? t("any reviewer", "যেকোনো রিভিউয়ার") : null);
  const [f, setF] = useState({ name: "", amount_from: "0", amount_below: "", currency: "", step1: "approver", step2: "" });
  const [d, setD] = useState({ from: "", to: "", starts: "", ends: "" });
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const step = (v: string) => (v === "approver" || v === "reviewer" ? { role: v, user: null } : v ? { role: null, user: Number(v) } : { role: null, user: null });
  const run = async (key: string, fn: () => Promise<unknown>, ok: string) => {
    setBusy(key);
    setMsg(null);
    try {
      await fn();
      setMsg({ text: ok });
      qc.invalidateQueries({ queryKey: ["approval-rules"] });
      qc.invalidateQueries({ queryKey: ["delegations"] });
    } catch (e: any) {
      setMsg({ text: e.message, bad: true });
    } finally {
      setBusy(null);
    }
  };
  const addRule = () => {
    const s1 = step(f.step1), s2 = step(f.step2);
    return run("rule", () => api("/approval-rules", { method: "POST", body: JSON.stringify({
      name: f.name, amount_from: f.amount_from || "0", amount_below: f.amount_below || null, currency: f.currency || null,
      step1_role: s1.role, step1_user_id: s1.user, step2_role: s2.role, step2_user_id: s2.user }) }), t("Rule saved.", "নিয়ম সংরক্ষিত।"));
  };
  const addDelegation = () => run("delegation", () => api("/delegations", { method: "POST", body: JSON.stringify({
    from_user_id: Number(d.from), to_user_id: Number(d.to), starts_on: d.starts, ends_on: d.ends }) }), t("Hand-over saved.", "দায়িত্ব হস্তান্তর সংরক্ষিত।"));
  const stepOptions = (blank: string) => (
    <>
      <option value="">{blank}</option>
      <option value="approver">{t("an approver", "একজন অনুমোদনকারী")}</option>
      <option value="reviewer">{t("any reviewer", "যেকোনো রিভিউয়ার")}</option>
      {people.map((p) => <option key={p.id} value={String(p.id)}>{p.name}</option>)}
    </>
  );
  const active = (rules.data || []).filter((r) => r.active);
  return (
    <Sheet title={t("Approval rules", "অনুমোদনের নিয়ম")} className="mt-6">
      {active.length === 0 ? <Empty>{t("No rule yet: one approval is enough, within each person's limit.", "এখনো কোনো নিয়ম নেই: প্রত্যেকের সীমার মধ্যে একটি অনুমোদনই যথেষ্ট।")}</Empty> : (
        <div className="overflow-x-auto"><table className="tbl min-w-[40rem] text-sm">
          <thead><tr><th>{t("Rule", "নিয়ম")}</th><th>{t("Amount", "অঙ্ক")}</th><th>{t("First", "প্রথম")}</th><th>{t("Then", "তারপর")}</th><th><span className="sr-only">{t("Remove", "সরান")}</span></th></tr></thead>
          <tbody>{active.map((r) => (
            <tr key={r.id}>
              <td>{r.name}{r.currency && <span className="num ml-2 text-xs text-muted">{r.currency}</span>}</td>
              <td className="whitespace-nowrap"><Money v={r.amount_from} ccy={r.currency} code={false} /> {t("to", "থেকে")} {r.amount_below ? <Money v={r.amount_below} ccy={r.currency} code={false} /> : t("any", "যেকোনো")}</td>
              <td>{who(r.step1_role, r.step1_user_id)}</td><td>{who(r.step2_role, r.step2_user_id) || <span className="text-muted">-</span>}</td>
              <td className="r"><Button variant="quiet" pending={busy === `drop${r.id}`} disabled={!!busy}
                onClick={() => run(`drop${r.id}`, () => raw(`/approval-rules/${r.id}`, { method: "DELETE" }), t("Rule removed.", "নিয়ম সরানো হয়েছে।"))}>{t("Remove", "সরান")}</Button></td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      <div className="grid gap-3 border-t border-rule px-4 py-4 text-[13px] sm:grid-cols-3">
        <label className="text-ink2">{t("Name", "নাম")}<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")} /></label>
        <label className="text-ink2">{t("From amount", "যে অঙ্ক থেকে")}<input value={f.amount_from} inputMode="decimal" onChange={(e) => setF({ ...f, amount_from: e.target.value })} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
        <label className="text-ink2">{t("Below amount (empty: no end)", "যে অঙ্কের নিচে (খালি: সীমা নেই)")}<input value={f.amount_below} inputMode="decimal" onChange={(e) => setF({ ...f, amount_below: e.target.value })} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
        <label className="text-ink2">{t("Currency (empty: any)", "মুদ্রা (খালি: যেকোনো)")}<input value={f.currency} onChange={(e) => setF({ ...f, currency: e.target.value.toUpperCase().slice(0, 3) })} className={clsx(inputCls, "num mt-1 block w-full")} /></label>
        <label className="text-ink2">{t("First approval by", "প্রথম অনুমোদন")}<select value={f.step1} onChange={(e) => setF({ ...f, step1: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")}>{stepOptions(t("choose", "বাছুন"))}</select></label>
        <label className="text-ink2">{t("Then (optional)", "তারপর (ঐচ্ছিক)")}<select value={f.step2} onChange={(e) => setF({ ...f, step2: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")}>{stepOptions(t("nobody else", "আর কেউ না"))}</select></label>
        <div className="sm:col-span-3"><Button variant="secondary" pending={busy === "rule"} disabled={!f.name.trim() || !!busy} onClick={addRule}>{t("Add the rule", "নিয়ম যোগ")}</Button></div>
      </div>
      <div className="border-t border-rule px-4 py-4 text-[13px]">
        <p className="mb-2 font-semibold text-ink">{t("Away: hand over approvals", "ছুটিতে: অনুমোদন হস্তান্তর")}</p>
        <div className="grid gap-3 sm:grid-cols-4">
          <label className="text-ink2">{t("Who is away", "কে ছুটিতে")}<select value={d.from} onChange={(e) => setD({ ...d, from: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")}><option value="">{t("choose", "বাছুন")}</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="text-ink2">{t("Approves instead", "বদলে অনুমোদন করবেন")}<select value={d.to} onChange={(e) => setD({ ...d, to: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")}><option value="">{t("choose", "বাছুন")}</option>{people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select></label>
          <label className="text-ink2">{t("From", "থেকে")}<input type="date" value={d.starts} onChange={(e) => setD({ ...d, starts: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")} /></label>
          <label className="text-ink2">{t("Until", "পর্যন্ত")}<input type="date" value={d.ends} onChange={(e) => setD({ ...d, ends: e.target.value })} className={clsx(inputCls, "mt-1 block w-full")} /></label>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button variant="secondary" pending={busy === "delegation"} disabled={!d.from || !d.to || !d.starts || !d.ends || !!busy} onClick={addDelegation}>{t("Hand over", "হস্তান্তর")}</Button>
          {msg && <span className={clsx(msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</span>}
        </div>
        {(delegations.data || []).length > 0 && (
          <ul className="mt-3 text-ink2">{(delegations.data || []).map((x) => <li key={x.id} className="flex flex-wrap items-center gap-x-3"><span>{name(x.from_user_id)} {t("to", "থেকে")} {name(x.to_user_id)}, <span className="num">{x.starts_on}</span> {t("to", "থেকে")} <span className="num">{x.ends_on}</span></span>
            <Button variant="quiet" pending={busy === `end${x.id}`} disabled={!!busy}
              onClick={() => run(`end${x.id}`, () => raw(`/delegations/${x.id}`, { method: "DELETE" }), t("Approvals are back with their owner.", "অনুমোদন আবার আগের জনের কাছে।"))}>{t("End now", "এখনই শেষ")}</Button></li>)}</ul>
        )}
      </div>
    </Sheet>
  );
}
