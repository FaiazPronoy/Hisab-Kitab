import clsx from "clsx";

/** A manila folder with its index tab and, inside, the double rule an
 * accountant draws under a final total. Flat, one ink, no fill effects. */
export function FolderMark({ size = 28, className }: { size?: number; className?: string }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" className={className} aria-hidden>
      <path d="M3 9.5V26a1.5 1.5 0 0 0 1.5 1.5h23A1.5 1.5 0 0 0 29 26V11a1.5 1.5 0 0 0-1.5-1.5H15l-2.6-3.2A1.5 1.5 0 0 0 11.2 5.7H4.5A1.5 1.5 0 0 0 3 7.2Z"
        fill="var(--color-back)" stroke="var(--color-ink)" strokeWidth="1.6" strokeLinejoin="round" />
      <path d="M9 17.5h14M9 21h14M9 23.2h14" stroke="var(--color-ink)" strokeWidth="1.6" strokeLinecap="round" />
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
