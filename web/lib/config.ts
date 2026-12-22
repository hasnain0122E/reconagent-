/** Where the FastAPI backend runs. API_URL (server only) wins, so the browser never needs it. */
export const API_URL =
  process.env.API_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

/** The httpOnly cookie that holds the API token. JavaScript in the page cannot read it. */
export const TOKEN_COOKIE = "ra_token";

/** How long the login cookie lives; the API token itself may expire sooner. */
export const SESSION_SECONDS = 60 * 60 * 8;
