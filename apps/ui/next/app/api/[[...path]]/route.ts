import type { NextRequest } from "next/server";

export const dynamic = "force-dynamic";

const forwardedHeaders = [
  "accept", "authorization", "cookie", "origin", "x-agent-effort", "x-agent-key", "x-agent-local", "x-agent-model", "x-agent-provider", "x-agent-workspace", "x-orbit-effort", "x-orbit-key", "x-orbit-local", "x-orbit-model", "x-orbit-provider", "content-type", "last-event-id", "traceparent", "tracestate", "baggage",
  // FastAPI marks the session cookie Secure when the browser came in over HTTPS.
  "x-forwarded-proto",
];

async function proxy(request: NextRequest) {
  const target = new URL(process.env.AGENT_API_URL || "http://127.0.0.1:8000");
  target.pathname = `${target.pathname.replace(/\/$/, "")}${request.nextUrl.pathname.slice(4) || "/"}`;
  target.search = request.nextUrl.search;

  const headers = new Headers({ "accept-encoding": "identity" });
  for (const name of forwardedHeaders) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }

  const body = request.method === "POST" || request.method === "PUT" || request.method === "PATCH" ? await request.arrayBuffer() : undefined;
  let upstream: Response;
  try {
    upstream = await fetch(target, {
      method: request.method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
      signal: request.signal,
    });
  } catch {
    return Response.json({ detail: "FastAPI is unavailable" }, { status: 502 });
  }

  const responseHeaders = new Headers(upstream.headers);
  for (const name of ["connection", "content-encoding", "content-length", "keep-alive", "transfer-encoding"]) {
    responseHeaders.delete(name);
  }
  return new Response(upstream.body, {
    status: upstream.status,
    headers: responseHeaders,
  });
}

export { proxy as GET, proxy as POST, proxy as PUT, proxy as PATCH, proxy as DELETE };
