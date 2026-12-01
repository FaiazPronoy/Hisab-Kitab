"use client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { LangProvider } from "@/lib/i18n";
import { getSession } from "@/lib/session";

export default function Providers({ children }: { children: ReactNode }) {
  const [qc] = useState(() => new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } }));
  // the next person to sign in on this browser starts with nothing from the last one
  useEffect(() => {
    let who = getSession()?.username;
    const changed = () => {
      const now = getSession()?.username;
      if (now !== who) qc.clear();
      who = now;
    };
    window.addEventListener("docintel-session", changed);
    return () => window.removeEventListener("docintel-session", changed);
  }, [qc]);
  return <QueryClientProvider client={qc}><LangProvider>{children}</LangProvider></QueryClientProvider>;
}
