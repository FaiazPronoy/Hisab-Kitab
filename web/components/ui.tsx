import clsx from "clsx";
import type { ButtonHTMLAttributes, ReactNode } from "react";
import { statusLabel, useLang } from "@/lib/i18n";
import { formatMoney } from "@/lib/money";

type Variant = "primary" | "secondary" | "quiet" | "danger";

/** pending: shows a spinner and disables the button while a server call runs */
export function Button({ variant = "primary", pending, className, children, disabled, ...p }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; pending?: boolean }) {
  return (
    <button
      type="button"
      {...p}
      disabled={disabled || pending}
      aria-busy={pending || undefined}
      className={clsx(
        "inline-flex h-9 items-center justify-center gap-2 rounded-[2px] px-3.5 text-sm font-medium whitespace-nowrap transition-colors disabled:cursor-not-allowed disabled:opacity-50 max-sm:h-11",
        variant === "primary" && "bg-ink text-on-ink hover:bg-ink2",
        variant === "secondary" && "border border-control bg-sheet text-ink hover:bg-carbon",
        variant === "quiet" && "text-cobalt underline-offset-4 hover:underline",
        variant === "danger" && "border border-failed bg-sheet text-failed hover:bg-failed-wash",
        className,
      )}
    >
      {pending && <Spinner />}
      {children}
    </button>
  );
}

/** a sheet laid on the folder: the container for one piece of work */
/** an index tab sticking up from a sheet, the way a file is labelled in a folder */
export function Tab({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="relative z-[1] -mb-px flex items-end justify-between gap-4">
      <h2 className="rounded-t-[4px] border border-b-0 border-rule bg-sheet px-4 pt-2 pb-1.5 text-[15px] font-semibold text-ink">{children}</h2>
      {right && <div className="pb-1.5">{right}</div>}
    </div>
  );
}

export function Sheet({ title, meta, right, children, className, id, tab }: { title?: ReactNode; meta?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; id?: string; tab?: ReactNode }) {
  if (tab) {
    return (
      <section id={id} className={clsx("min-w-0", className)}>
        <Tab right={right}>{tab}{meta ? <span className="num ml-2 text-xs font-normal text-muted">{meta}</span> : null}</Tab>
        <div className="paper rounded-[4px] rounded-tl-none">{children}</div>
      </section>
    );
  }
  return (
    <section id={id} className={clsx("paper min-w-0 rounded-[4px]", className)}>
      {title && (
        <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1 border-b border-rule px-4 py-3">
          <h2 className="text-base font-semibold text-ink">{title}</h2>
          {meta && <span className="text-[13px] text-muted">{meta}</span>}
          {right && <div className="ml-auto flex items-center gap-2">{right}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

// status is a word first, in its own ink; never a pill or a dot
const TONE: Record<string, string> = {
  done: "text-passed", auto_validated: "text-passed", approved: "text-passed", matched: "text-passed", paid: "text-ink",
  needs_review: "text-review", completed_with_errors: "text-review", warning: "text-review", draft: "text-review",
  processing: "text-cobalt", finalizing: "text-cobalt", queued: "text-muted", info: "text-muted", file_made: "text-cobalt",
  failed: "text-failed", rejected: "text-failed", error: "text-failed", critical: "text-failed", overdue: "text-failed",
  file_created: "text-cobalt", sent: "text-cobalt", confirmed: "text-passed", partly_confirmed: "text-review",
  needs_attention: "text-failed", exception: "text-failed", returned: "text-failed", cancelled: "text-muted",
  suggested: "text-cobalt", unmatched: "text-failed", ignored: "text-muted", resolved: "text-passed",
};

export function Status({ value, className }: { value: string; className?: string }) {
  const { lang } = useLang();
  const tone = TONE[value] || TONE[value.split(" ").pop() || ""] || "text-ink2";
  return (
    <span className={clsx("inline-block text-[13px] font-semibold whitespace-nowrap first-letter:uppercase", tone, value === "paid" && "underline decoration-rule decoration-2 underline-offset-4", className)}>
      {statusLabel(value, lang)}
    </span>
  );
}

export function Confidence({ c, reason, source }: { c: number | null; reason?: string | null; source?: string | null }) {
  const { t } = useLang();
  if (reason) {
    const why: Record<string, [string, string]> = {
      not_on_document: ["not on the page", "পাতায় নেই"], unverified: ["removed, not on the page", "পাতায় না পাওয়ায় বাদ"],
      unparseable: ["could not read", "পড়া যায়নি"], not_in_sheet: ["no such column", "এই কলাম নেই"],
    };
    const w = why[reason];
    return <span className="shrink-0 text-xs text-muted">{w ? t(w[0], w[1]) : reason.replaceAll("_", " ")}</span>;
  }
  if (source === "user") return <span className="shrink-0 text-xs font-medium text-cobalt">{t("fixed by hand", "হাতে ঠিক করা")}</span>;
  if (source === "memory") return <span className="shrink-0 text-xs font-medium text-cobalt" title={t("Found with a label learned from an earlier fix", "আগের সংশোধন থেকে শেখা লেবেল দিয়ে পাওয়া")}>{t("learned", "শেখা")}</span>;
  if (c == null) return null;
  const p = Math.round(c * 100);
  return (
    <span className={clsx("num w-10 shrink-0 text-right text-xs", c < 0.78 ? "font-medium text-review" : "text-muted")} title={t(`Confidence ${p}%`, `নিশ্চয়তা ${p}%`)}>
      {p}%
    </span>
  );
}

export function Empty({ children, action, art }: { children: ReactNode; action?: ReactNode; art?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-5 text-sm text-ink2">
      <div className="flex items-center gap-4">
        {art}
        <p className="max-w-prose text-pretty">{children}</p>
      </div>
      {action}
    </div>
  );
}

export function Loading({ rows = 4 }: { rows?: number }) {
  const { t } = useLang();
  return (
    <div className="rounded-[4px] border border-rule bg-sheet" role="status">
      <span className="sr-only">{t("Loading", "লোড হচ্ছে")}</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="flex items-center gap-4 border-b border-rule px-4 py-3.5 last:border-0" aria-hidden>
          <span className="h-3 w-40 bg-carbon" />
          <span className="h-3 w-24 bg-carbon" />
          <span className="ml-auto h-3 w-16 bg-carbon" />
        </div>
      ))}
    </div>
  );
}

export function ErrorNote({ children, retry }: { children: ReactNode; retry?: () => void }) {
  const { t } = useLang();
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-[4px] border border-failed bg-failed-wash px-4 py-3 text-sm text-failed" role="alert">
      <span>{children}</span>
      {retry && <button type="button" onClick={retry} className="font-semibold underline underline-offset-2">{t("Try again", "আবার চেষ্টা করুন")}</button>}
    </div>
  );
}

export function Note({ children, tone = "plain" }: { children: ReactNode; tone?: "plain" | "good" | "warn" | "pen" }) {
  return (
    <p className={clsx("rounded-[4px] border px-3 py-2 text-sm", {
      plain: "border-rule bg-carbon text-ink2", good: "border-passed/40 bg-passed-wash text-passed",
      warn: "border-review/40 bg-review-wash text-review", pen: "border-cobalt/40 bg-cobalt-wash text-ink",
    }[tone])}>{children}</p>
  );
}

export function Spinner() {
  return <span className="hk-spin inline-block h-3.5 w-3.5 shrink-0 rounded-full border-2 border-current border-r-transparent" aria-hidden />;
}

export function PageTitle({ title, sub, right }: { title: ReactNode; sub?: ReactNode; right?: ReactNode }) {
  return (
    // a ledger page heading: the title sits on a ruled line, like the head of a column in the book
    <div className="mb-7 flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-b border-ink pb-3">
      <div className="min-w-0">
        <h1 className="text-[30px] leading-tight font-semibold tracking-[-0.025em] text-ink">{title}</h1>
        {sub && <p className="mt-1 max-w-[62ch] text-sm text-ink2">{sub}</p>}
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

export function SectionTitle({ children, right }: { children: ReactNode; right?: ReactNode }) {
  return (
    <div className="mt-9 mb-3 flex items-baseline gap-3">
      <h2 className="text-base font-semibold text-ink">{children}</h2>
      {right && <div className="ml-auto">{right}</div>}
    </div>
  );
}

/** money with its currency, figures in mono; lakh grouping for taka; a negative amount in brackets and the failed ink */
export function Money({ v, ccy, className, code = true }: { v: string | number | null | undefined; ccy?: string | null; className?: string; code?: boolean }) {
  if (v == null || v === "") return <span className={clsx("text-muted", className)}>-</span>;
  const f = formatMoney(String(v), ccy);
  return (
    <span className={clsx("num whitespace-nowrap", f.negative && "text-failed", className)}>
      {f.negative ? `(${f.text})` : f.text}
      {ccy && code ? <span className="ml-1 text-xs text-muted">{ccy}</span> : null}
    </span>
  );
}

export const inputCls = "h-9 rounded-[2px] border border-control bg-sheet px-3 text-sm text-ink placeholder:text-muted hover:border-ink2 focus:border-cobalt focus:outline-none focus:ring-2 focus:ring-cobalt/20 max-sm:h-11";
export const linkCls = "font-medium text-cobalt underline-offset-4 hover:underline";
