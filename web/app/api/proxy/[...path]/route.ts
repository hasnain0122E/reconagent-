import { type NextRequest, NextResponse } from "next/server";

import { API_URL, TOKEN_COOKIE } from "@/lib/config";
import { upstreamFetch } from "@/lib/upstream";

export const maxDuration = 60;

const REQUEST_HEADERS = ["content-type", "accept", "last-event-id"];
const RESPONSE_HEADERS = [
  "content-type",
  "content-disposition",
  "cache-control",
  "x-content-type-options",
  "x-accel-buffering",
  "x-request-id",
];

/**
 * Passes browser calls to the API with the token from the httpOnly cookie, so the token never
 * reaches page scripts. Bodies and answers are streamed: uploads, files and live events.
 */
async function forward(request: NextRequest, ctx: RouteContext<"/api/proxy/[...path]">) {
  const { path } = await ctx.params;
  if (path.some((seg) => seg === "." || seg === ".." || seg.includes("/") || seg.includes("\\"))) {
    return NextResponse.json({ code: "bad_request", message: "Invalid path" }, { status: 400 });
  }
  const url = new URL(`${API_URL}/${path.map(encodeURIComponent).join("/")}`);
  url.search = request.nextUrl.search;

  const headers = new Headers();
  for (const name of REQUEST_HEADERS) {
    const value = request.headers.get(name);
    if (value) headers.set(name, value);
  }
  const token = request.cookies.get(TOKEN_COOKIE)?.value;
  if (token) headers.set("authorization", `Bearer ${token}`);

  const hasBody = request.method !== "GET" && request.method !== "HEAD";
  const init: RequestInit & { duplex?: "half" } = {
    method: request.method,
    headers,
    body: hasBody ? request.body : undefined,
    duplex: hasBody ? "half" : undefined,
    cache: "no-store",
    signal: request.signal,
  };
  let upstream: Response;
  try {
    upstream = await upstreamFetch(url, init);
  } catch {
    return NextResponse.json(
      { code: "unavailable", message: "The API cannot be reached" },
      { status: 503 },
    );
  }

  const out = new Headers();
  for (const name of RESPONSE_HEADERS) {
    const value = upstream.headers.get(name);
    if (value) out.set(name, value);
  }
  const response = new NextResponse(upstream.body, { status: upstream.status, headers: out });
  if (upstream.status === 401) response.cookies.delete(TOKEN_COOKIE);
  return response;
}

export { forward as DELETE, forward as GET, forward as PATCH, forward as POST, forward as PUT };
