import "./globals.css";
import type { ReactNode } from "react";
import { Noto_Serif_Bengali, Schibsted_Grotesk, Spline_Sans_Mono } from "next/font/google";
import Shell from "@/components/Shell";
import Providers from "@/components/Providers";

const sans = Schibsted_Grotesk({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--hk-sans", display: "swap" });
const mono = Spline_Sans_Mono({ subsets: ["latin"], weight: ["400", "500"], variable: "--hk-mono", display: "swap" });
const bangla = Noto_Serif_Bengali({ subsets: ["bengali"], weight: ["400", "500", "600"], variable: "--hk-bangla", display: "swap" });

export const metadata = {
  title: { default: "Hisab Kitab", template: "%s | Hisab Kitab" },
  description: "Accounts payable that reads invoices, checks every value against the page, and pays what is approved",
};

export const viewport = { themeColor: "#efe6d2" };

// runs before paint, so a dark-theme user never sees a light flash; light is the default
const THEME = `try{if(localStorage.getItem("hk.theme")==="dark")document.documentElement.classList.add("dark")}catch(e){}`;

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" className={`${sans.variable} ${mono.variable} ${bangla.variable}`} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME }} />
      </head>
      <body className="min-h-screen antialiased">
        <Providers>
          <a href="#main" className="sr-only z-50 rounded-[2px] bg-sheet px-3 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:top-3 focus:left-3">Skip to content</a>
          <Shell>{children}</Shell>
        </Providers>
      </body>
    </html>
  );
}
