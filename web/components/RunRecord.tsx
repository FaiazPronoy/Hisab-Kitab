"use client";
import { Fragment } from "react";
import { useLang } from "@/lib/i18n";

export type Run = { provider: string | null; models: string[]; prompt_versions: string[]; prompt_hash: string; schema_version: string;
  calls: number; cached_calls: number; purposes: string[]; tokens_in: number; tokens_out: number; cost_usd: number; model_ms: number;
  total_ms: number; read_at: string };

/** how this invoice was read, so the result can be traced and run again the same way */
export default function RunRecord({ run }: { run: Run | null | undefined }) {
  const { t } = useLang();
  const offline = run?.provider === "mock";
  const rows: [string, string, React.ReactNode][] = run ? [
    ["Read by", "পড়েছে", offline ? t("the offline rule parser, on this machine", "অফলাইন নিয়ম-ভিত্তিক পার্সার, এই কম্পিউটারেই") : `${run.provider}, ${run.models.join(", ")}`],
    ["Prompt", "প্রম্পট", <span key="p" className="num">{run.prompt_versions.join(", ")} <span className="text-muted">#{run.prompt_hash}</span></span>],
    ["Answer schema", "উত্তরের কাঠামো", <span key="s" className="num">#{run.schema_version}</span>],
    ["Model calls", "মডেল কল", <span key="c" className="num">{run.calls}{run.cached_calls ? t(`, ${run.cached_calls} from cache`, `, ${run.cached_calls}টি ক্যাশ থেকে`) : ""}</span>],
    ["Tokens", "টোকেন", <span key="k" className="num">{run.tokens_in.toLocaleString("en-US")} {t("in", "ইনপুট")}, {run.tokens_out.toLocaleString("en-US")} {t("out", "আউটপুট")}</span>],
    ["Cost", "খরচ", <span key="m" className="num">${run.cost_usd.toFixed(4)}</span>],
    ["Time", "সময়", <span key="ti" className="num">{(run.total_ms / 1000).toFixed(2)} s{run.model_ms ? t(`, ${(run.model_ms / 1000).toFixed(2)} s in the model`, `, মডেলে ${(run.model_ms / 1000).toFixed(2)} s`) : ""}</span>],
    ["Read at", "পড়ার সময়", <span key="r" className="num">{new Date(run.read_at).toLocaleString()}</span>],
  ] : [];
  return (
    <details className="paper rounded-[4px]">
      <summary className="cursor-pointer px-4 py-3 text-sm font-semibold">{t("How this was read", "কীভাবে পড়া হয়েছে")}</summary>
      {!run ? <p className="border-t border-rule px-4 py-3 text-sm text-ink2">{t("Read from a spreadsheet row by code, or before run records were kept. No model call is recorded.", "স্প্রেডশিটের সারি থেকে কোড দিয়ে পড়া, অথবা রেকর্ড রাখা শুরুর আগে পড়া। কোনো মডেল কল লেখা নেই।")}</p> : (
        <dl className="grid grid-cols-[minmax(7rem,auto)_1fr] gap-x-4 gap-y-1.5 border-t border-rule px-4 py-3 text-sm">
          {rows.map(([en, bn, v]) => <Fragment key={en}><dt className="text-ink2">{t(en, bn)}</dt><dd className="text-ink">{v}</dd></Fragment>)}
        </dl>
      )}
    </details>
  );
}
