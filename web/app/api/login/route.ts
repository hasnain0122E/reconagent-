import { cookies } from "next/headers";
import { z } from "zod";

import { API_URL, SESSION_SECONDS, TOKEN_COOKIE } from "@/lib/config";

const Login = z.object({ email: z.string().min(3).max(200), password: z.string().min(1).max(200) });
const Answer = z.object({ access_token: z.string(), user: z.unknown() });

/** Logs in at the API and keeps the token in an httpOnly cookie, out of reach of page scripts. */
export async function POST(request: Request) {
  const parsed = Login.safeParse(await request.json().catch(() => null));
  if (!parsed.success) {
    return Response.json({ code: "invalid", message: "Email and password are required" }, { status: 422 });
  }
  let upstream: Response;
  try {
    upstream = await fetch(`${API_URL}/auth/login`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(parsed.data),
      cache: "no-store",
    });
  } catch {
    return Response.json(
      { code: "unavailable", message: "The API cannot be reached" },
      { status: 503 },
    );
  }
  const body: unknown = await upstream.json().catch(() => ({}));
  if (!upstream.ok) return Response.json(body, { status: upstream.status });
  const answer = Answer.parse(body);
  (await cookies()).set(TOKEN_COOKIE, answer.access_token, {
    httpOnly: true,
    sameSite: "lax",
    secure: process.env.NODE_ENV === "production",
    path: "/",
    maxAge: SESSION_SECONDS,
  });
  return Response.json(answer.user);
}
