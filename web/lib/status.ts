/** One semantic colour per invoice status, used consistently across every page. */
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
  neutral:
    "bg-slate-100 text-slate-700 ring-1 ring-inset ring-slate-200 dark:bg-slate-800/80 dark:text-slate-200 dark:ring-slate-700",
  info: "bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200 dark:bg-blue-950/70 dark:text-blue-200 dark:ring-blue-800",
  warning:
    "bg-amber-50 text-amber-800 ring-1 ring-inset ring-amber-200 dark:bg-amber-950/70 dark:text-amber-200 dark:ring-amber-800",
  danger:
    "bg-rose-50 text-rose-700 ring-1 ring-inset ring-rose-200 dark:bg-rose-950/70 dark:text-rose-200 dark:ring-rose-800",
  success:
    "bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-200 dark:bg-emerald-950/70 dark:text-emerald-200 dark:ring-emerald-800",
};

export const TONE_DOTS: Record<Tone, string> = {
  neutral: "bg-slate-400",
  info: "bg-blue-600",
  warning: "bg-amber-500",
  danger: "bg-rose-600",
  success: "bg-emerald-600",
};
