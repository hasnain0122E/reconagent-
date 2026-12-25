import { CheckCircle2 } from "lucide-react";

import type { InvoiceDetail } from "@/lib/api";
import { money, words } from "@/lib/format";

type LineMatch = {
  line_no: number;
  description: string | null;
  qty: string | null;
  unit_price: string | null;
  po_line_no: number | null;
  po_unit_price: string | null;
  qty_received: string | null;
  qty_already_invoiced: string | null;
  reason_codes: string[];
};

const PRICE = new Set(["PRICE_VARIANCE"]);
const QTY = new Set(["QTY_EXCEEDS_RECEIPT", "PO_EXHAUSTED"]);
const bad = "bg-rose-50 text-rose-800 dark:bg-rose-950/60 dark:text-rose-200 font-semibold";

/** Each invoice line next to its PO line and what was received. Failed cells are highlighted. */
export function MatchingTab({ invoice }: { invoice: InvoiceDetail }) {
  const match = invoice.match_result;
  if (!match) return <p className="pt-3 text-sm text-muted-foreground">Not checked yet.</p>;
  const details = match.details as { line_results?: LineMatch[]; expected_total?: string | null };
  const lines = details.line_results ?? [];
  const currency = invoice.currency;
  const totalBad = match.reason_codes.includes("TOTAL_VARIANCE");

  return (
    <div className="flex flex-col gap-4 pt-2">
      <div className="flex flex-wrap items-center gap-2">
        {match.passed ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
            <CheckCircle2 className="size-3.5" aria-hidden="true" />
            All checks passed
          </span>
        ) : (
          match.reason_codes.map((code) => (
            <span
              key={code}
              className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200"
            >
              {words(code)}
            </span>
          ))
        )}
      </div>

      {lines.length > 0 && (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="border-b bg-slate-50/80 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2.5 font-medium">Line</th>
                <th className="px-3 py-2.5 text-right font-medium">Invoice qty</th>
                <th className="px-3 py-2.5 text-right font-medium">Received</th>
                <th className="px-3 py-2.5 text-right font-medium">Prior inv.</th>
                <th className="px-3 py-2.5 text-right font-medium">Inv. price</th>
                <th className="px-3 py-2.5 text-right font-medium">PO price</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {lines.map((line) => {
                const priceBad = line.reason_codes.some((code) => PRICE.has(code));
                const qtyBad = line.reason_codes.some((code) => QTY.has(code));
                return (
                  <tr key={line.line_no}>
                    <td className="px-3 py-2.5">
                      <p className="font-medium text-foreground">
                        {line.line_no}. {line.description ?? "—"}
                      </p>
                      {line.po_line_no === null ? (
                        <p className="mt-0.5 text-xs text-rose-700">Not on the purchase order</p>
                      ) : (
                        line.reason_codes.length > 0 && (
                          <p className="mt-0.5 text-xs text-amber-800">
                            {line.reason_codes.map(words).join(", ")}
                          </p>
                        )
                      )}
                    </td>
                    <td className={`px-3 py-2.5 text-right font-mono text-xs tabular-nums ${qtyBad ? bad : ""}`}>
                      {line.qty ?? "—"}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-xs text-muted-foreground tabular-nums">
                      {line.qty_received ?? "—"}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-xs text-muted-foreground tabular-nums">
                      {line.qty_already_invoiced ?? "—"}
                    </td>
                    <td className={`px-3 py-2.5 text-right font-mono text-xs tabular-nums ${priceBad ? bad : ""}`}>
                      {money(line.unit_price, currency)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono text-xs text-muted-foreground tabular-nums">
                      {money(line.po_unit_price, currency)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {details.expected_total && (
        <div
          className={`flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5 text-xs ${
            totalBad
              ? "border-rose-200 bg-rose-50 text-rose-800"
              : "border-border bg-muted/40 text-muted-foreground"
          }`}
        >
          <span>
            Invoice total{" "}
            <strong className="font-mono font-semibold text-foreground">
              {money(invoice.total, currency)}
            </strong>
          </span>
          <span>
            Expected from PO{" "}
            <strong className="font-mono font-semibold text-foreground">
              {money(details.expected_total, currency)}
            </strong>
          </span>
        </div>
      )}
    </div>
  );
}
