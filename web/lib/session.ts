import "server-only";

import { cookies } from "next/headers";

import { type Me, toApiError } from "./api";
import { API_URL, TOKEN_COOKIE } from "./config";
import { upstreamFetch } from "./upstream";

/**
 * The logged-in user, or null when there is no valid session.
 * A plain fetch: openapi-fetch makes a random request id, which Next forbids while prerendering.
 */
export async function currentUser(): Promise<Me | null> {
  const token = (await cookies()).get(TOKEN_COOKIE)?.value;
  if (!token) return null;
  const response = await upstreamFetch(`${API_URL}/auth/me`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (response.status === 401) return null;
  if (!response.ok) throw await toApiError(response);
  return (await response.json()) as Me;
}
