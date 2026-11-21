"use client";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

type Mention = { id: number; invoice_id: string; author: string; body: string; created_at: string; supplier_name: string | null; invoice_number: string | null };

/** notes where a colleague wrote @you; shown only when there are any */
export default function Mentions() {
  const { t } = useLang();
  const q = useQuery({ queryKey: ["mentions"], queryFn: () => api<Mention[]>("/notes/mentions"), refetchInterval: 20000 });
  const rows = (q.data || []).slice(0, 4);
  if (!rows.length) return null;
  return (
    <section aria-labelledby="mentions-h">
      <h2 id="mentions-h" className="text-base font-semibold">{t("Asked of you", "আপনাকে জিজ্ঞেস করা")}</h2>
      <ul className="mt-2 border-t border-rule">
        {rows.map((m) => (
          <li key={m.id} className="border-b border-rule">
            <Link href={`/invoices/${m.invoice_id}`} className="block py-2.5 text-sm no-underline hover:bg-folder/70">
              <span className="block text-[13px] text-ink2"><span className="font-semibold text-ink">{m.author}</span> {t("on", "লিখেছেন")} {m.supplier_name || m.invoice_number}</span>
              <span className="mt-0.5 line-clamp-2 block text-ink">{m.body}</span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
