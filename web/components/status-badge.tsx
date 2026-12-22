import { words } from "@/lib/format";
import { TONE_CLASSES, toneOf } from "@/lib/status";

export function StatusBadge({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium whitespace-nowrap ${TONE_CLASSES[toneOf(status)]}`}
      data-status={status}
    >
      {words(status)}
    </span>
  );
}
