import "server-only";

/**
 * fetch to the API, trying a GET once more if the connection broke before an answer.
 * Node reuses idle connections; uvicorn closes them after 5 seconds, and a request can land
 * on one just as it closes ("other side closed"). Requests with a body are never repeated.
 */
export async function upstreamFetch(url: string | URL, init: RequestInit = {}): Promise<Response> {
  const method = (init.method ?? "GET").toUpperCase();
  try {
    return await fetch(url, init);
  } catch (error) {
    if ((method !== "GET" && method !== "HEAD") || init.signal?.aborted) throw error;
    return fetch(url, init);
  }
}
