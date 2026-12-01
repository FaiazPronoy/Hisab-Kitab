"use client";
import { useLang } from "@/lib/i18n";

// A Mushak 6.3 invoice filed in a manila folder, with the pen box around the line the total was read from.
export default function FiledInvoice() {
  const { t } = useLang();
  const rows: [string, string, string][] = [
    ["Corrugated cartons", "500", "4,62,500.00"],
    ["Packing tape", "100", "25,22,498.00"],
    ["Pallet hire", "10", "2,03,763.10"],
  ];
  return (
    <figure className="relative w-full max-w-[30rem] justify-self-center lg:justify-self-end" aria-label={t("Example: a total and the line it was read from", "উদাহরণ: একটি মোট আর যে লাইন থেকে পড়া")}>
      {/* the folder: a back cover with an index tab */}
      <div className="absolute -top-7 left-6 h-8 rounded-t-[4px] border border-b-0 border-rule bg-manila px-4 pt-1.5 text-xs text-ink2" aria-hidden>
        {t("Padma Packaging Ltd", "পদ্মা প্যাকেজিং লিমিটেড")}
      </div>
      <div className="rounded-[4px] border border-rule bg-manila p-4 pb-0 sm:p-6 sm:pb-0">
        <div className="paper relative -mb-px translate-y-0 rounded-t-[2px] px-5 pt-5 pb-6 text-[12px] text-ink2 sm:rotate-[-0.6deg] sm:px-7">
          <div className="flex items-start justify-between border-b border-ink pb-2">
            <div>
              <p className="text-[15px] font-semibold text-ink">Padma Packaging Ltd</p>
              <p className="num mt-0.5">BIN 0009679290810</p>
            </div>
            <p className="text-right font-semibold text-ink">MUSHAK-6.3<br /><span className="font-normal text-ink2">{t("Tax invoice", "কর চালানপত্র")}</span></p>
          </div>
          <div className="num mt-2 flex justify-between"><span>Challan No CH-2026-58635</span><span>18/02/2026</span></div>
          <table className="num mt-3 w-full">
            <tbody>
              {rows.map(([d, q, a]) => (
                <tr key={d} className="border-b border-rule"><td className="py-1 font-sans">{d}</td><td className="py-1 text-right">{q}</td><td className="py-1 text-right">{a}</td></tr>
              ))}
            </tbody>
          </table>
          <div className="num mt-3 ml-auto grid w-[15rem] max-w-full grid-cols-[1fr_auto] gap-y-1">
            <span>Taxable value</span><span className="text-right">33,27,494.70</span>
            <span>VAT 15%</span><span className="text-right">4,99,124.21</span>
            <span className="relative col-span-2 -mx-2 mt-1 grid grid-cols-[1fr_auto] px-2 py-1 font-semibold text-ink">
              <span>Total payable</span><span className="text-right">38,26,618.91</span>
              <svg className="pointer-events-none absolute inset-0 h-full w-full overflow-visible" aria-hidden>
                <rect className="hk-evidence" x="1" y="1" width="calc(100% - 2px)" height="calc(100% - 2px)" fill="rgba(31,79,184,0.08)" stroke="var(--color-cobalt)" strokeWidth="2" />
              </svg>
            </span>
          </div>
        </div>
      </div>
      <figcaption className="mt-4 grid grid-cols-[6rem_1fr] gap-x-3 gap-y-1 text-[13px]">
        <span className="text-muted">{t("Total", "মোট")}</span><span className="num text-ink">38,26,618.91 BDT</span>
        <span className="text-muted">{t("Read from", "যেখান থেকে")}</span><span className="num text-cobalt">P1:L19, &ldquo;Total payable 38,26,618.91&rdquo;</span>
        <span className="text-muted">{t("Checks", "যাচাই")}</span><span className="text-passed">{t("VAT at 15%, BIN has 13 digits, total adds up", "ভ্যাট ১৫%, BIN ১৩ অঙ্ক, যোগফল মেলে")}</span>
      </figcaption>
    </figure>
  );
}

