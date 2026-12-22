import "server-only";

import { cookies } from "next/headers";

import { ApiError, type Me, serverApi } from "./api";
import { TOKEN_COOKIE } from "./config";

/** The logged-in user, or null when there is no valid session. */
export async function currentUser(): Promise<Me | null> {
  const token = (await cookies()).get(TOKEN_COOKIE)?.value;
  if (!token) return null;
  try {
    return (await serverApi(token).GET("/auth/me")).data ?? null;
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}
