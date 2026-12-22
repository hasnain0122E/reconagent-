import createClient, { type Middleware } from "openapi-fetch";

import type { components, paths } from "./api-types";
import { API_URL } from "./config";

export type Schemas = components["schemas"];
export type InvoiceSummary = Schemas["InvoiceSummary"];
export type InvoiceDetail = Schemas["InvoiceDetail"];
export type ActionOption = Schemas["ActionOption"];
export type Me = Schemas["MeOut"];
export type Role = Me["role"];

/** An error from the API, in its {code, message} shape. */
export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

function isErrorBody(body: unknown): body is { code: string; message: string } {
  return (
    typeof body === "object" &&
    body !== null &&
    typeof (body as Record<string, unknown>).code === "string" &&
    typeof (body as Record<string, unknown>).message === "string"
  );
}

export async function toApiError(response: Response): Promise<ApiError> {
  try {
    const body: unknown = await response.clone().json();
    if (isErrorBody(body)) return new ApiError(response.status, body.code, body.message);
  } catch {
    // not JSON: fall through to a generic message
  }
  return new ApiError(response.status, "error", `Request failed (${response.status})`);
}

const throwOnError: Middleware = {
  async onResponse({ response }) {
    if (response.ok) return undefined;
    if (response.status === 401 && typeof window !== "undefined") {
      const next = encodeURIComponent(window.location.pathname);
      // A full page load on purpose: it drops every cached query of the old session.
      // eslint-disable-next-line @next/next/no-location-assign-relative-destination
      window.location.assign(`/login?next=${next}`);
    }
    throw await toApiError(response);
  },
};

/** Browser client. Calls go through /api/proxy, which adds the token from the cookie. */
export const api = createClient<paths>({ baseUrl: "/api/proxy" });
api.use(throwOnError);

/** Server client for server components and route handlers. */
export function serverApi(token: string) {
  const client = createClient<paths>({
    baseUrl: API_URL,
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  client.use(throwOnError);
  return client;
}

/** The data of a call that did not throw. */
export function must<T>(result: { data?: T }): T {
  if (result.data === undefined) throw new ApiError(500, "error", "Empty response");
  return result.data;
}
