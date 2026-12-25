import { words } from "@/lib/format";
import { TONE_CLASSES, TONE_DOTS, toneOf } from "@/lib/status";

export function StatusBadge({ status }: { status: string }) {
  const tone = toneOf(status);
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONE_CLASSES[tone]}`}
      data-status={status}
    >
      <span className={`size-1.5 rounded-full ${TONE_DOTS[tone]}`} aria-hidden="true" />
      {words(status)}
    </span>
  );
}
