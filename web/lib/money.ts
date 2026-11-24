/**
 * Money is formatted from its decimal string, never through a float, so a
 * crore figure keeps every paisa. Taka and rupees are grouped in lakh and
 * crore (1,08,005.95); every other currency in thousands (108,005.95).
 */
const LAKH = new Set(["BDT", "INR"]);
const PLAIN = /^-?\d+(\.\d+)?$/;

function groupThousands(whole: string): string {
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

function groupLakh(whole: string): string {
  if (whole.length <= 3) return whole;
  const head = whole.slice(0, -3);
  const tail = whole.slice(-3);
  return `${head.replace(/\B(?=(\d{2})+(?!\d))/g, ",")},${tail}`;
}

export type Formatted = { text: string; negative: boolean };

/** "-418649.25", "BDT" gives { text: "4,18,649.25", negative: true } */
export function formatMoney(v: string, ccy?: string | null): Formatted {
  const s = v.trim().replace(/,/g, "");
  if (!PLAIN.test(s)) return { text: v, negative: false };
  const negative = s.startsWith("-");
  const [whole, frac = ""] = (negative ? s.slice(1) : s).split(".");
  const cents = (frac + "00").slice(0, Math.max(2, frac.length));
  const grouped = ccy && LAKH.has(ccy.toUpperCase()) ? groupLakh(whole) : groupThousands(whole);
  return { text: `${grouped}.${cents}`, negative: negative && /[1-9]/.test(whole + cents) };
}

/** the same, with an accountant's brackets for a negative amount */
export function moneyText(v: string, ccy?: string | null): string {
  const f = formatMoney(v, ccy);
  return f.negative ? `(${f.text})` : f.text;
}
