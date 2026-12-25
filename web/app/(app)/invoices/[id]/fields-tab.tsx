"use client";

import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type InvoiceDetail, must, type Schemas } from "@/lib/api";
import { useRefreshInvoices } from "@/lib/decisions";

type FieldName = Exclude<NonNullable<Schemas["FieldsIn"]["confirmed_fields"]>[number], "lines">;
type Line = { description: string; qty: string; unit_price: string; line_total: string };

const FIELDS: { name: FieldName; label: string; type?: string; mono?: boolean }[] = [
  { name: "vendor_name", label: "Vendor name" },
  { name: "vendor_tax_id", label: "Vendor tax ID", mono: true },
  { name: "invoice_number", label: "Invoice number", mono: true },
  { name: "po_number", label: "PO number", mono: true },
  { name: "invoice_date", label: "Invoice date", type: "date" },
  { name: "due_date", label: "Due date", type: "date" },
  { name: "currency", label: "Currency", mono: true },
  { name: "subtotal", label: "Subtotal", mono: true },
  { name: "tax", label: "Tax", mono: true },
  { name: "total", label: "Total", mono: true },
];
const LOW_CONFIDENCE = 0.8; // R-06: the same threshold as domain/confidence.py

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));

function startValues(invoice: InvoiceDetail): Record<FieldName, string> {
  return Object.fromEntries(FIELDS.map(({ name }) => [name, text(invoice[name])])) as Record<
    FieldName,
    string
  >;
}

function startLines(invoice: InvoiceDetail): Line[] {
  return invoice.lines.map((line) => ({
    description: text(line.description),
    qty: text(line.qty),
    unit_price: text(line.unit_price),
    line_total: text(line.line_total),
  }));
}

/** The extracted fields. Low-confidence ones are amber until a person changes or confirms them. */
export function FieldsTab({ invoice, editable }: { invoice: InvoiceDetail; editable: boolean }) {
  const [values, setValues] = useState(() => startValues(invoice));
  const [lines, setLines] = useState(() => startLines(invoice));
  const [confirmed, setConfirmed] = useState<Set<FieldName>>(new Set());
  const refresh = useRefreshInvoices();
  const confidence = (invoice.field_confidence ?? {}) as Record<string, number>;
  const unsure = (name: string) =>
    typeof confidence[name] === "number" && confidence[name] < LOW_CONFIDENCE;
  const initial = startValues(invoice);
  const linesChanged = JSON.stringify(lines) !== JSON.stringify(startLines(invoice));

  const save = useMutation({
    mutationFn: async () => {
      const fields: Partial<Record<FieldName, string | null>> = {};
      for (const { name } of FIELDS) {
        if (values[name] !== initial[name]) fields[name] = values[name] === "" ? null : values[name];
      }
      const body: Schemas["FieldsIn"] = {
        ...fields,
        confirmed_fields: [...confirmed].filter((name) => values[name] === initial[name]),
      };
      if (linesChanged) {
        body.lines = lines.map((line) => ({
          description: line.description || null,
          qty: line.qty || null,
          unit_price: line.unit_price || null,
          line_total: line.line_total || null,
        }));
      }
      return must(
        await api.PATCH("/invoices/{invoice_id}/fields", {
          params: { path: { invoice_id: invoice.id } },
          body,
        }),
      );
    },
    onSuccess: () => {
      toast.success("Saved. The checks run again.");
      refresh(invoice.id);
      setTimeout(() => refresh(invoice.id), 2500);
    },
  });

  const dirty =
    linesChanged || confirmed.size > 0 || FIELDS.some(({ name }) => values[name] !== initial[name]);

  return (
    <form
      className="flex flex-col gap-5 pt-2"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {!editable && (
        <p className="rounded-lg border border-border/70 bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          Fields are read-only unless the invoice is waiting for a manual fix.
        </p>
      )}
      <div className="grid gap-3.5 sm:grid-cols-2">
        {FIELDS.map(({ name, label, type, mono }) => {
          const highlight = unsure(name) && !confirmed.has(name) && values[name] === initial[name];
          return (
            <div key={name} className="flex flex-col gap-1.5">
              <Label htmlFor={name} className="text-xs text-muted-foreground">
                {label}
                {unsure(name) && (
                  <span className="ml-1.5 rounded bg-amber-50 px-1.5 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                    {Math.round(confidence[name] * 100)}% sure
                  </span>
                )}
              </Label>
              <Input
                id={name}
                type={type ?? "text"}
                value={values[name]}
                disabled={!editable}
                className={`${mono ? "font-mono text-xs" : ""} ${
                  highlight ? "border-amber-400 bg-amber-50/70 dark:bg-amber-950/50" : ""
                }`}
                onChange={(event) => setValues({ ...values, [name]: event.target.value })}
              />
              {editable && unsure(name) && values[name] === initial[name] && (
                <label className="flex cursor-pointer items-center gap-1.5 text-xs text-amber-800">
                  <input
                    type="checkbox"
                    className="accent-amber-600"
                    checked={confirmed.has(name)}
                    onChange={(event) => {
                      const next = new Set(confirmed);
                      if (event.target.checked) next.add(name);
                      else next.delete(name);
                      setConfirmed(next);
                    }}
                  />
                  I checked this against the document
                </label>
              )}
            </div>
          );
        })}
      </div>

      <div className="flex flex-col gap-2">
        <p className="text-xs font-semibold text-foreground">Line items ({lines.length})</p>
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="border-b bg-slate-50/80 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-2.5 py-2 font-medium">#</th>
                <th className="px-2.5 py-2 font-medium">Description</th>
                <th className="px-2.5 py-2 font-medium">Qty</th>
                <th className="px-2.5 py-2 font-medium">Unit price</th>
                <th className="px-2.5 py-2 font-medium">Line total</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {lines.map((line, index) => (
                <tr key={index}>
                  <td className="px-2.5 py-1.5 font-mono text-xs text-muted-foreground">
                    {index + 1}
                  </td>
                  {(["description", "qty", "unit_price", "line_total"] as const).map((key) => (
                    <td key={key} className="p-1.5">
                      <Input
                        aria-label={`Line ${index + 1} ${key.replace("_", " ")}`}
                        value={line[key]}
                        disabled={!editable}
                        className={key === "description" ? "text-xs" : "font-mono text-xs"}
                        inputMode={key === "description" ? undefined : "decimal"}
                        onChange={(event) =>
                          setLines(
                            lines.map((row, i) =>
                              i === index ? { ...row, [key]: event.target.value } : row,
                            ),
                          )
                        }
                      />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {editable && (
        <div className="flex justify-end border-t pt-3">
          <Button type="submit" disabled={!dirty || save.isPending}>
            {save.isPending ? "Saving…" : "Save and check again"}
          </Button>
        </div>
      )}
    </form>
  );
}
