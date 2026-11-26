"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import clsx from "clsx";
import { useState, type FormEvent } from "react";
import { useSession } from "@/components/Shell";
import { Button, ErrorNote, Loading, Money, PageTitle, Sheet, inputCls } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";
import ApprovalRules from "@/components/ApprovalRules";
import FxRates from "@/components/FxRates";

type Person = { id: number; username: string; name: string; role: "clerk" | "approver"; is_admin: boolean; active: boolean;
  approval_limit: string | null; effective_limit: number | null };

function Row({ p, me }: { p: Person; me: boolean }) {
  const { t } = useLang();
  const qc = useQueryClient();
  const [limit, setLimit] = useState(p.approval_limit ?? "");
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const change = async (what: string, patch: Record<string, unknown>) => {
    setBusy(what);
    setErr(null);
    try {
      await api(`/users/${p.id}`, { method: "PATCH", body: JSON.stringify(patch) });
      qc.invalidateQueries({ queryKey: ["people"] });
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(null);
    }
  };
  return (
    <tr className={clsx(!p.active && "[&>td]:text-muted")}>
      <td>
        <span className="font-medium">{p.name}</span>{me && <span className="ml-2 text-xs text-muted">{t("you", "আপনি")}</span>}
        <span className="num block text-xs text-muted">{p.username}{p.is_admin ? t(", admin", ", অ্যাডমিন") : ""}</span>
        {err && <span className="block text-xs text-failed" role="alert">{err}</span>}
      </td>
      <td>
        <select value={p.role} disabled={!!busy || !p.active} onChange={(e) => change("role", { role: e.target.value })}
          aria-label={t(`Role of ${p.name}`, `${p.name}-এর ভূমিকা`)} className="h-9 rounded-[2px] border border-control bg-sheet px-2 text-sm max-sm:h-11">
          <option value="clerk">{t("Clerk", "ক্লার্ক")}</option>
          <option value="approver">{t("Approver", "অনুমোদনকারী")}</option>
        </select>
      </td>
      <td>
        <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); change("limit", limit === "" ? { clear_limit: true } : { approval_limit: limit }); }}>
          <input value={limit} onChange={(e) => setLimit(e.target.value)} inputMode="decimal" placeholder={t("role default", "ভূমিকার নিয়ম")}
            aria-label={t(`Approval limit of ${p.name}`, `${p.name}-এর অনুমোদন সীমা`)} className={clsx(inputCls, "num w-32 text-right placeholder:font-sans")} disabled={!p.active} />
          {limit !== (p.approval_limit ?? "") && <Button type="submit" variant="secondary" pending={busy === "limit"}>{t("Save", "রাখুন")}</Button>}
        </form>
        <span className="mt-1 block text-xs text-ink2">{p.effective_limit == null ? t("approves any amount", "যেকোনো অঙ্ক অনুমোদন") : <>{t("under", "এর কম")} <Money v={p.effective_limit} /></>}</span>
      </td>
      <td className="r">
        {!me && <Button variant={p.active ? "danger" : "secondary"} pending={busy === "active"} disabled={!!busy}
          onClick={() => change("active", { active: !p.active })}>{p.active ? t("Disable", "বন্ধ করুন") : t("Enable again", "আবার চালু")}</Button>}
      </td>
    </tr>
  );
}

function AddPerson() {
  const { t } = useLang();
  const qc = useQueryClient();
  const [f, setF] = useState({ username: "", name: "", role: "clerk", password: "", approval_limit: "" });
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ text: string; bad?: boolean } | null>(null);
  const add = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setMsg(null);
    try {
      const body = { ...f, approval_limit: f.approval_limit === "" ? null : f.approval_limit };
      const p = await api<Person>("/users", { method: "POST", body: JSON.stringify(body) });
      setF({ username: "", name: "", role: "clerk", password: "", approval_limit: "" });
      setMsg({ text: t(`${p.name} can sign in as ${p.username}.`, `${p.name} এখন ${p.username} নামে সাইন ইন করতে পারবেন।`) });
      qc.invalidateQueries({ queryKey: ["people"] });
    } catch (x: any) {
      setMsg({ text: x.message, bad: true });
    } finally {
      setBusy(false);
    }
  };
  const field = (k: keyof typeof f, label: string, extra: Record<string, unknown> = {}) => (
    <label className="grid gap-1 text-sm text-ink2">{label}
      <input value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })} className={clsx(inputCls, "w-full min-w-0")} required={k !== "approval_limit"} {...extra} />
    </label>
  );
  return (
    <Sheet title={t("Add a reviewer", "রিভিউয়ার যোগ করুন")}>
      <form onSubmit={add} className="grid gap-4 p-4">
        {field("name", t("Full name", "পুরো নাম"), { autoComplete: "off" })}
        {field("username", t("Signs in as", "সাইন ইন নাম"), { autoComplete: "off", autoCapitalize: "none", pattern: "[A-Za-z0-9_.]{2,50}", spellCheck: false })}
        {field("password", t("First password, 8 characters or more", "প্রথম পাসওয়ার্ড, অন্তত ৮ অক্ষর"), { type: "password", autoComplete: "new-password", minLength: 8 })}
        <label className="grid gap-1 text-sm text-ink2">{t("Role", "ভূমিকা")}
          <select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} className={clsx(inputCls, "w-full min-w-0")}>
            <option value="clerk">{t("Clerk: fixes values, approves small invoices", "ক্লার্ক: মান ঠিক করেন, ছোট ইনভয়েস অনুমোদন করেন")}</option>
            <option value="approver">{t("Approver: large invoices, bank changes, payments", "অনুমোদনকারী: বড় ইনভয়েস, ব্যাংক বদল, পেমেন্ট")}</option>
          </select>
        </label>
        {field("approval_limit", t("Approval limit (leave empty for the role's default)", "অনুমোদন সীমা (ভূমিকার নিয়মের জন্য খালি রাখুন)"), { inputMode: "decimal" })}
        <Button type="submit" pending={busy} className="justify-self-start">{t("Add this reviewer", "এই রিভিউয়ার যোগ করুন")}</Button>
        {msg && <p className={clsx("text-sm", msg.bad ? "text-failed" : "text-ink2")} role="status">{msg.text}</p>}
      </form>
    </Sheet>
  );
}

export default function People() {
  const { t } = useLang();
  const session = useSession();
  const q = useQuery({ queryKey: ["people"], queryFn: () => api<Person[]>("/users"), enabled: !!session?.is_admin });
  const head = <PageTitle title={t("People", "লোকজন")} sub={t("Who can review and approve, and up to what amount", "কে রিভিউ আর অনুমোদন করতে পারেন, কত অঙ্ক পর্যন্ত")} />;
  if (session && !session.is_admin) return <>{head}<ErrorNote>{t("Only an admin can manage people.", "শুধু অ্যাডমিন লোকজন সামলাতে পারেন।")}</ErrorNote></>;
  return (
    <>
      {head}
      <div className="grid grid-cols-[minmax(0,1fr)] items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,22rem)]">
        {q.isLoading ? <Loading rows={3} /> : q.isError ? <ErrorNote retry={() => q.refetch()}>{(q.error as Error).message}</ErrorNote> : (
          <Sheet>
            <div className="overflow-x-auto">
              <table className="tbl min-w-[40rem] text-sm">
                <thead><tr><th>{t("Person", "ব্যক্তি")}</th><th>{t("Role", "ভূমিকা")}</th><th>{t("Approves invoices", "যত অঙ্ক অনুমোদন করেন")}</th><th className="r"><span className="sr-only">{t("Access", "প্রবেশ")}</span></th></tr></thead>
                <tbody>{(q.data || []).map((p) => <Row key={p.id} p={p} me={p.username === session?.username} />)}</tbody>
              </table>
            </div>
          </Sheet>
        )}
        <AddPerson />
      </div>
      {q.data && <ApprovalRules people={q.data.filter((p) => p.active)} />}
      {q.data && <FxRates admin />}
    </>
  );
}
