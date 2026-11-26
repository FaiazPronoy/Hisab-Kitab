import type { NextRequest } from "next/server";

/**
 * The browser talks only to this server-side proxy. It adds the API key,
 * which lives in the web server's environment (API_KEY), never in client code,
 * and passes the visitor's address for the API's rate limits.
 */
export const dynamic = "force-dynamic";

const UPSTREAM = (process.env.API_INTERNAL_URL || "http://localhost:8000/api/v1").replace(/\/$/, "");
const DROP = new Set(["host", "connection", "content-length", "accept-encoding", "x-api-key", "x-client-ip", "cookie", "x-forwarded-for"]);

async function forward(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const key = process.env.API_KEY;
  if (!key) return Response.json({ detail: "The web server has no API_KEY set." }, { status: 500 });
  const { path } = await ctx.params;
  const url = new URL(req.url);
  url.searchParams.delete("api_key");
  const target = `${UPSTREAM}/${path.map(encodeURIComponent).join("/")}${url.search}`;
  const headers = new Headers();
  req.headers.forEach((v, k) => {
    if (!DROP.has(k.toLowerCase())) headers.set(k, v);
  });
  headers.set("X-API-Key", key);
  // the first address in X-Forwarded-For is the visitor when a reverse proxy sits in front; otherwise this is unknown
  const visitor = (req.headers.get("x-forwarded-for") || "").split(",")[0].trim() || req.headers.get("x-real-ip") || "";
  if (visitor) headers.set("X-Client-IP", visitor);
  const init: RequestInit & { duplex?: "half" } = { method: req.method, headers, redirect: "manual", cache: "no-store" };
  if (req.method !== "GET" && req.method !== "HEAD") {
    init.body = req.body;
    init.duplex = "half";
  }
  let r: Response;
  try {
    r = await fetch(target, init);
  } catch {
    return Response.json({ detail: "The API is not reachable. It may be starting; try again in a minute." }, { status: 502 });
  }
  const out = new Headers(r.headers);
  ["content-encoding", "content-length", "transfer-encoding", "connection"].forEach((h) => out.delete(h));
  return new Response(r.body, { status: r.status, statusText: r.statusText, headers: out });
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
