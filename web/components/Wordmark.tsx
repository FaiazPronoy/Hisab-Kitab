import clsx from "clsx";

/** An invoice with its corner folded, a cobalt tick for a checked value and the
 * double rule an accountant draws under a final total. One ink, one pen. */
export function FolderMark({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" className={className} aria-hidden>
      <path d="M7 3.5h12.5L26 10v16.5A1.5 1.5 0 0 1 24.5 28h-16A1.5 1.5 0 0 1 7 26.5V5A1.5 1.5 0 0 1 8.5 3.5Z"
        fill="var(--color-sheet)" stroke="var(--color-ink)" strokeWidth="1.7" strokeLinejoin="round" />
      <path d="M19.5 3.5V8.5A1.5 1.5 0 0 0 21 10h5" fill="var(--color-manila)" stroke="var(--color-ink)" strokeWidth="1.7" strokeLinejoin="round" />
      <path d="M11 21.5h11M11 24.3h11" stroke="var(--color-ink)" strokeWidth="1.7" strokeLinecap="round" />
      <path d="M11.2 14.6l3 3 6-6.6" fill="none" stroke="var(--color-cobalt)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

/** The name set in type: English over the total's double rule, Bangla beneath. */
export default function Wordmark({ size = "md", className }: { size?: "md" | "lg"; className?: string }) {
  const lg = size === "lg";
  return (
    <span className={clsx("inline-flex items-start gap-2.5 text-ink", className)}>
      <FolderMark size={lg ? 36 : 28} className="shrink-0" />
      <span className="inline-block leading-none">
        <span className={clsx("block font-bold tracking-[-0.025em]", lg ? "text-[24px]" : "text-[19px]")}>Hisab Kitab</span>
        {/* the ledger's double underline under a final total */}
        <span className={clsx("block border-y border-ink", lg ? "mt-1.5 h-[4px]" : "mt-1 h-[3.5px]")} aria-hidden />
        <span lang="bn" className={clsx("block font-bangla font-medium text-ink2", lg ? "mt-1.5 text-[15px]" : "mt-1 text-[13px]")}>হিসাব কিতাব</span>
      </span>
    </span>
  );
}
