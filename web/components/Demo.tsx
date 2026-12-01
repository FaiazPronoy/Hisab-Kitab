"use client";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { api } from "@/lib/api";
import { useLang } from "@/lib/i18n";

export type SystemFlags = { demo_mode?: boolean; demo_logins?: boolean; uploads?: boolean; demo_reset_hours?: number | null };

export function useSystem() {
  return useQuery({ queryKey: ["system"], queryFn: () => api<SystemFlags & Record<string, any>>("/system"), staleTime: 60_000, retry: 1 });
}

/** the public demo says so on every page, in both languages */
export function DemoBanner() {
  const { t } = useLang();
  const sys = useSystem();
  if (!sys.data?.demo_mode) return null;
  return (
    <p role="note" className="border-b border-rule bg-sheet px-4 py-2 text-center text-[13px] text-ink2">
      {t("Public demo with synthetic data. Companies, invoices and bank accounts are made up, and everything resets daily.",
        "কৃত্রিম তথ্যের পাবলিক ডেমো। কোম্পানি, ইনভয়েস আর ব্যাংক অ্যাকাউন্ট বানানো, আর সবকিছু প্রতিদিন নতুন করে শুরু হয়।")}
    </p>
  );
}

const STEPS: [string, string, string][] = [
  ["/review", "Open the top invoice waiting for review.", "রিভিউয়ের অপেক্ষায় থাকা প্রথম ইনভয়েসটি খুলুন।"],
  ["/review", "Click a field: the box on the page shows where it was read.", "একটি ঘরে ক্লিক করুন: পাতার বাক্স দেখায় কোথা থেকে পড়া হয়েছে।"],
  ["/review", "Approve it, or fix a value first and see the checks run again.", "অনুমোদন করুন, অথবা আগে একটি মান ঠিক করে দেখুন যাচাই আবার চলে।"],
  ["/due", "On What is due, tick approved invoices and plan a payment run.", "কী বাকি পাতায় অনুমোদিত ইনভয়েস বেছে পেমেন্ট রান পরিকল্পনা করুন।"],
  ["/payments", "Make the bank file and mark it sent: nothing is paid yet.", "ব্যাংক ফাইল বানিয়ে পাঠানো চিহ্নিত করুন: এখনো কিছু পরিশোধ হয়নি।"],
  ["/bank", "Read the sample bank statement: one payment is confirmed, one waits as an exception.", "নমুনা ব্যাংক স্টেটমেন্ট পড়ুন: একটি পেমেন্ট নিশ্চিত, একটি ব্যতিক্রম হিসেবে অপেক্ষায়।"],
  ["/bank", "Settle the exception with a reason. The payment history keeps every step.", "কারণ লিখে ব্যতিক্রমটি মীমাংসা করুন। পেমেন্টের ইতিহাসে প্রতিটি ধাপ থাকে।"],
];

/** a two-minute path through the product, shown on the public demo */
export function DemoTour() {
  const { t } = useLang();
  const sys = useSystem();
  if (!sys.data?.demo_mode) return null;
  return (
    <section className="paper mb-6 rounded-[4px] px-4 py-4" aria-labelledby="tour-h">
      <h2 id="tour-h" className="text-sm font-semibold">{t("A two-minute tour", "দুই মিনিটের ঘোরা")}</h2>
      <ol className="mt-2 grid gap-1 text-[13px] text-ink2 sm:grid-cols-2">
        {STEPS.map(([href, en, bn], k) => (
          <li key={k} className="flex gap-2"><span className="num w-4 shrink-0 text-muted">{k + 1}</span>
            <Link href={href} className="text-ink2 no-underline hover:text-cobalt hover:underline">{t(en, bn)}</Link></li>
        ))}
      </ol>
    </section>
  );
}

/** an upload form, or on the public demo a line saying why there is none */
export function IfUploads({ children }: { children: ReactNode }) {
  const { t } = useLang();
  const sys = useSystem();
  if (sys.data?.uploads !== false) return <>{children}</>;
  return <p className="text-sm text-ink2">{t("Uploads are off in this demo; its samples are already loaded.", "এই ডেমোতে আপলোড বন্ধ; নমুনা আগে থেকেই লোড করা।")}</p>;
}
