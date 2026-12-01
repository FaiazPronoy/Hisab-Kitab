import type { NextRequest } from "next/server";
import { readCookie, sameSite, sessionCookie } from "@/lib/cookie";

/**
 * The browser talks only to this server-side proxy. It adds the API key, which
 * lives in the web server's environment (API_KEY), and the reviewer's session,
 * which lives in an HttpOnly cookie. Neither is ever in client code, so page
 * scripts cannot read them. It also passes the visitor's address for the API's
 * rate limits.
 */
export const dynamic = "force-dynamic";

const UPSTREAM = (process.env.API_INTERNAL_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
const DROP = new Set(["host", "connection", "content-length", "accept-encoding", "x-api-key", "x-client-ip", "cookie", "authorization", "x-forwarded-for"]);
const SIGN_IN = new Set(["auth/login", "auth/demo", "auth/password"]);
const SESSION_SECONDS = 60 * 60 * Number(process.env.TOKEN_HOURS || 12);

async function forward(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const key = process.env.API_KEY;
  if (!key) return Response.json({ detail: "The web server has no API_KEY set." }, { status: 500 });
  const { path } = await ctx.params;
  // a dot segment would leave /api/v1 on the API with the key attached
  if (path.some((p) => p === "." || p === "..")) return Response.json({ detail: "Not found." }, { status: 404 });
  const route = path.join("/");
  const reading = req.method === "GET" || req.method === "HEAD";
  if (!reading && !sameSite(req.headers.get("origin"), req.headers.get("host"), req.headers.get("sec-fetch-site"))) {
    return Response.json({ detail: "This request came from another site." }, { status: 403 });
  }
  const secure = (req.headers.get("x-forwarded-proto") || new URL(req.url).protocol).startsWith("https");
  if (route === "auth/logout" && req.method === "POST") {
    return Response.json({ ok: true }, { headers: { "Set-Cookie": sessionCookie("", secure, 0) } });
  }
  const url = new URL(req.url);
  url.searchParams.delete("api_key");
  const target = `${UPSTREAM}/${path.map(encodeURIComponent).join("/")}${url.search}`;
  const headers = new Headers();
  req.headers.forEach((v, k) => {
    if (!DROP.has(k.toLowerCase())) headers.set(k, v);
  });
  headers.set("X-API-Key", key);
  const token = readCookie(req.headers.get("cookie"));
  if (token) headers.set("Authorization", `Bearer ${token}`);
  // the first address in X-Forwarded-For is the visitor when a reverse proxy sits in front; otherwise this is unknown
  const visitor = (req.headers.get("x-forwarded-for") || "").split(",")[0].trim() || req.headers.get("x-real-ip") || "";
  if (visitor) headers.set("X-Client-IP", visitor);
  const init: RequestInit & { duplex?: "half" } = { method: req.method, headers, redirect: "manual", cache: "no-store" };
  if (!reading) {
    init.body = req.body;
    init.duplex = "half";
  }
  let r: Response;
  try {
    r = await fetch(target, init);
  } catch {
    return Response.json({ detail: "The API is not reachable. It may be starting; try again in a minute." }, { status: 502 });
  }
  if (r.ok && SIGN_IN.has(route)) {
    // the token stays on the server side of the browser: into the cookie, out of the body
    const { token: fresh, ...rest } = await r.json();
    return Response.json(rest, { headers: { "Set-Cookie": sessionCookie(fresh, secure, SESSION_SECONDS) } });
  }
  const out = new Headers(r.headers);
  ["content-encoding", "content-length", "transfer-encoding", "connection"].forEach((h) => out.delete(h));
  return new Response(r.body, { status: r.status, statusText: r.statusText, headers: out });
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
