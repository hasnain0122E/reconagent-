import { toast } from "sonner";

import { toApiError } from "./api";

/** Download a file through the proxy (the token stays in the httpOnly cookie). */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const response = await fetch(`/api/proxy/${path}`);
  if (!response.ok) {
    toast.error((await toApiError(response)).message);
    return;
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}
