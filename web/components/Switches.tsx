"use client";
import { useEffect, useState } from "react";
import { useLang } from "@/lib/i18n";
import { isDark, toggleTheme } from "@/lib/session";

const button = "grid h-10 min-w-10 place-items-center rounded-[2px] px-2 text-[13px] font-semibold text-ink2 hover:bg-sheet hover:text-ink";

/** The language and theme switches, kept together at the top of every screen. */
export default function Switches() {
  const { t, lang, setLang } = useLang();
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const read = () => setDark(isDark());
    read();
    window.addEventListener("hk-theme", read);
    return () => window.removeEventListener("hk-theme", read);
  }, []);
  const themeLabel = dark ? t("Light theme", "লাইট থিম") : t("Dark theme", "ডার্ক থিম");
  return (
    <div className="flex items-center gap-1">
      <button type="button" className={button} onClick={() => setLang(lang === "bn" ? "en" : "bn")}
        lang={lang === "bn" ? "en" : "bn"} aria-label={lang === "bn" ? "Read in English" : "বাংলায় পড়ুন"}>
        {lang === "bn" ? "EN" : "বাং"}
      </button>
      <button type="button" className={button} onClick={() => setDark(toggleTheme())} aria-label={themeLabel} title={themeLabel}>
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          {dark ? (
            <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>
          ) : (
            <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
          )}
        </svg>
      </button>
    </div>
  );
}
