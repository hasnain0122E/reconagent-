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
const bad = "bg-red-50 text-red-900 dark:bg-red-950 dark:text-red-200 font-medium";

/** Each invoice line next to its PO line and what was received. Failed cells are red. */
export function MatchingTab({ invoice }: { invoice: InvoiceDetail }) {
  const match = invoice.match_result;
  if (!match) return <p className="pt-2 text-sm text-muted-foreground">Not checked yet.</p>;
  const details = match.details as { line_results?: LineMatch[]; expected_total?: string | null };
  const lines = details.line_results ?? [];
  const currency = invoice.currency;
  return (
    <div className="flex flex-col gap-4 pt-2">
      <div className="flex flex-wrap gap-2">
        {match.passed ? (
          <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-xs font-medium text-emerald-900">All checks passed</span>
        ) : (
          match.reason_codes.map((code) => (
            <span key={code} className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
              {words(code)}
            </span>
          ))
        )}
      </div>
      {lines.length > 0 && (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left">
              <tr>
                <th className="p-2">Line</th>
                <th className="p-2 text-right">Invoice qty</th>
                <th className="p-2 text-right">Received</th>
                <th className="p-2 text-right">Already invoiced</th>
                <th className="p-2 text-right">Invoice price</th>
                <th className="p-2 text-right">PO price</th>
              </tr>
            </thead>
            <tbody>
              {lines.map((line) => {
                const priceBad = line.reason_codes.some((code) => PRICE.has(code));
                const qtyBad = line.reason_codes.some((code) => QTY.has(code));
                return (
                  <tr key={line.line_no} className="border-t">
                    <td className="p-2">
                      <p>{line.line_no}. {line.description ?? "—"}</p>
                      {line.po_line_no === null ? (
                        <p className="text-xs text-red-700">Not on the purchase order</p>
                      ) : (
                        line.reason_codes.length > 0 && (
                          <p className="text-xs text-amber-700">{line.reason_codes.map(words).join(", ")}</p>
                        )
                      )}
                    </td>
                    <td className={`p-2 text-right tabular-nums ${qtyBad ? bad : ""}`}>{line.qty ?? "—"}</td>
                    <td className="p-2 text-right tabular-nums">{line.qty_received ?? "—"}</td>
                    <td className="p-2 text-right tabular-nums">{line.qty_already_invoiced ?? "—"}</td>
                    <td className={`p-2 text-right tabular-nums ${priceBad ? bad : ""}`}>{money(line.unit_price, currency)}</td>
                    <td className="p-2 text-right tabular-nums">{money(line.po_unit_price, currency)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {details.expected_total && (
        <p className={`text-sm ${match.reason_codes.includes("TOTAL_VARIANCE") ? "text-red-700" : ""}`}>
          Invoice total {money(invoice.total, currency)} · expected from the PO {money(details.expected_total, currency)}
        </p>
      )}
    </div>
  );
}
