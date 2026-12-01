/** The session cookie: set and read only by the web server, never by page scripts. */
export const COOKIE = "hk_session";

export function readCookie(header: string | null): string | null {
  for (const part of (header || "").split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === COOKIE && v.length) return v.join("=") || null;
  }
  return null;
}

export function sessionCookie(token: string, secure: boolean, maxAge: number): string {
  return `${COOKIE}=${token}; Path=/; HttpOnly; SameSite=Strict; Max-Age=${maxAge}${secure ? "; Secure" : ""}`;
}

/** A request that changes something must come from a page of this site. */
export function sameSite(origin: string | null, host: string | null, fetchSite: string | null): boolean {
  if (fetchSite) return fetchSite === "same-origin" || fetchSite === "none";
  if (!origin) return true; // not a browser: it has no cookie to misuse
  try {
    return new URL(origin).host === host;
  } catch {
    return false;
  }
}
