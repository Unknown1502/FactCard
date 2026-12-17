// Runtime proxy to the FastAPI backend. BACKEND_URL is read at request time (not build time), so one image works anywhere.
import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";
const HOP = new Set(["connection", "keep-alive", "transfer-encoding", "host", "content-length", "accept-encoding"]);

async function proxy(req: NextRequest, ctx: { params: Promise<{ path: string[] }> }) {
  const { path } = await ctx.params;
  const backend = (process.env.BACKEND_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const target = `${backend}/api/${path.map(encodeURIComponent).join("/")}${req.nextUrl.search}`;
  const headers = new Headers();
  req.headers.forEach((v, k) => { if (!HOP.has(k.toLowerCase())) headers.set(k, v); });
  try {
    const hasBody = !["GET", "HEAD"].includes(req.method);
    const res = await fetch(target, { method: req.method, headers, body: hasBody ? await req.arrayBuffer() : undefined, cache: "no-store", redirect: "manual" });
    const out = new Headers();
    res.headers.forEach((v, k) => { if (!HOP.has(k.toLowerCase()) && k.toLowerCase() !== "content-encoding") out.set(k, v); });
    return new Response(res.body, { status: res.status, headers: out });
  } catch {
    return Response.json({ error: { code: "BACKEND_UNREACHABLE", message: "The FactCard API is not reachable. Start the backend and retry.", details: {} } }, { status: 502 });
  }
}
export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
