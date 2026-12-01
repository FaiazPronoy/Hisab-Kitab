/** who is signed in, for the page to show; the session itself is an HttpOnly cookie */
export type Session = { name: string; role: "clerk" | "approver"; username: string; approval_limit: number | null; is_admin?: boolean };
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

/** ends the session on the server first (the cookie is out of reach of this script), then forgets who it was */
export async function signOut() {
  try {
    await fetch("/api/v1/auth/logout", { method: "POST" });
  } finally {
    setSession(null);
  }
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
