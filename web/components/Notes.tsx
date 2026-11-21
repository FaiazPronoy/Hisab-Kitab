"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";
import { Button, Sheet } from "@/components/ui";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Note = { id: number; author: string; body: string; mentions: string[]; created_at: string };

// @username shows in pen ink when it reached a colleague
function Body({ n }: { n: Note }) {
  const parts = n.body.split(/(@[A-Za-z0-9_.]{2,50})/g);
  return <>{parts.map((p, k) => (p.startsWith("@") && n.mentions.includes(p.slice(1).toLowerCase().replace(/\.$/, ""))
    ? <span key={k} className="font-medium text-cobalt">{p}</span> : <span key={k}>{p}</span>))}</>;
}

export default function Notes({ invoiceId }: { invoiceId: string }) {
  const { t } = useLang();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notes", invoiceId], queryFn: () => api<Note[]>(`/invoices/${invoiceId}/notes`) });
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const notes = q.data || [];

  const add = async (e: FormEvent) => {
    e.preventDefault();
    if (!text.trim()) return;
    setBusy(true);
    setErr(null);
    try {
      await api(`/invoices/${invoiceId}/notes`, { method: "POST", body: JSON.stringify({ body: text }) });
      setText("");
      qc.invalidateQueries({ queryKey: ["notes", invoiceId] });
      qc.invalidateQueries({ queryKey: ["inv", invoiceId] });
      qc.invalidateQueries({ queryKey: ["mentions"] });
    } catch (x: any) {
      setErr(x.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Sheet title={t("Notes", "নোট")} meta={notes.length ? String(notes.length) : undefined}>
      {notes.length > 0 && (
        <ol>
          {notes.map((n) => (
            <li key={n.id} className="border-b border-rule px-4 py-3 text-sm">
              <p className="text-[13px]"><span className="font-semibold text-ink">{n.author}</span> <span className="text-muted">{new Date(n.created_at).toLocaleString()}</span></p>
              <p className="mt-1 whitespace-pre-wrap text-ink"><Body n={n} /></p>
            </li>
          ))}
        </ol>
      )}
      <form onSubmit={add} className="px-4 py-3">
        <label htmlFor={`note-${invoiceId}`} className="sr-only">{t("Write a note", "নোট লিখুন")}</label>
        <textarea id={`note-${invoiceId}`} value={text} onChange={(e) => setText(e.target.value)} rows={2} maxLength={2000}
          placeholder={t("What did you check? Write @farhan to ask a colleague", "কী দেখলেন? সহকর্মীকে জিজ্ঞেস করতে @farhan লিখুন")}
          className="w-full resize-y rounded-[2px] border border-control bg-sheet px-3 py-2 text-sm text-ink placeholder:text-muted focus:border-cobalt focus:ring-2 focus:ring-cobalt/20 focus:outline-none" />
        <div className="mt-2 flex items-center gap-3">
          <Button type="submit" variant="secondary" pending={busy} disabled={!text.trim()}>{t("Add note", "নোট যোগ করুন")}</Button>
          {err && <span className="text-sm text-failed" role="alert">{err}</span>}
        </div>
      </form>
    </Sheet>
  );
}
