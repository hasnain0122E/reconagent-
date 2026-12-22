import { cookies } from "next/headers";

import { TOKEN_COOKIE } from "@/lib/config";

export async function POST() {
  (await cookies()).delete(TOKEN_COOKIE);
  return new Response(null, { status: 204 });
}
