import { type NextRequest, NextResponse } from "next/server";

import { TOKEN_COOKIE } from "@/lib/config";

/** Sends visitors without a session to /login. An optimistic check only: the API decides. */
export function proxy(request: NextRequest) {
  if (request.cookies.has(TOKEN_COOKIE)) return NextResponse.next();
  const login = new URL("/login", request.url);
  login.searchParams.set("next", request.nextUrl.pathname);
  return NextResponse.redirect(login);
}

export const config = {
  // /api routes answer 401 themselves; large uploads must not pass through Proxy.
  matcher: ["/((?!api|login|_next/static|_next/image|favicon.ico).*)"],
};
