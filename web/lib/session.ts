export type Session = { token: string; name: string; role: "clerk" | "approver"; username: string; approval_limit: number | null; is_admin?: boolean };
const KEY = "docintel.session";

export function getSession(): Session | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

export function setSession(s: Session | null) {
  try {
    if (s) localStorage.setItem(KEY, JSON.stringify(s));
    else localStorage.removeItem(KEY);
  } catch {}
  window.dispatchEvent(new Event("docintel-session"));
}

export function isDark() {
  return document.documentElement.classList.contains("dark");
}

export function toggleTheme() {
  const dark = document.documentElement.classList.toggle("dark");
  try { localStorage.setItem("hk.theme", dark ? "dark" : "light"); } catch {}
  window.dispatchEvent(new Event("hk-theme"));
  return dark;
}
