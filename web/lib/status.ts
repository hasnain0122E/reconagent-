/** One colour per invoice status, used on every page. */
export type Tone = "neutral" | "info" | "warning" | "danger" | "success";

const TONES: Record<string, Tone> = {
  RECEIVED: "neutral",
  EXTRACTED: "neutral",
  MATCHED: "info",
  PENDING_APPROVAL: "info",
  EXCEPTION: "warning",
  NEEDS_MANUAL: "warning",
  UNKNOWN_VENDOR: "warning",
  ON_HOLD: "warning",
  DISPUTED: "danger",
  REJECTED: "danger",
  APPROVED_FOR_PAYMENT: "success",
  PAID: "success",
};

export const STATUSES = Object.keys(TONES);

export function toneOf(status: string): Tone {
  return TONES[status] ?? "neutral";
}

export const TONE_CLASSES: Record<Tone, string> = {
  neutral: "bg-muted text-muted-foreground",
  info: "bg-sky-100 text-sky-900 dark:bg-sky-950 dark:text-sky-200",
  warning: "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200",
  danger: "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200",
  success: "bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200",
};
