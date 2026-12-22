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

const FIELDS: { name: FieldName; label: string; type?: string }[] = [
  { name: "vendor_name", label: "Vendor name" },
  { name: "vendor_tax_id", label: "Vendor tax ID" },
  { name: "invoice_number", label: "Invoice number" },
  { name: "po_number", label: "PO number" },
  { name: "invoice_date", label: "Invoice date", type: "date" },
  { name: "due_date", label: "Due date", type: "date" },
  { name: "currency", label: "Currency" },
  { name: "subtotal", label: "Subtotal" },
  { name: "tax", label: "Tax" },
  { name: "total", label: "Total" },
];
const LOW_CONFIDENCE = 0.8; // R-06: the same threshold as domain/confidence.py

const text = (value: unknown) => (value === null || value === undefined ? "" : String(value));

function startValues(invoice: InvoiceDetail): Record<FieldName, string> {
  return Object.fromEntries(FIELDS.map(({ name }) => [name, text(invoice[name])])) as Record<FieldName, string>;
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
  const unsure = (name: string) => typeof confidence[name] === "number" && confidence[name] < LOW_CONFIDENCE;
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
      className="flex flex-col gap-4 pt-2"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {!editable && (
        <p className="text-sm text-muted-foreground">Fields can be changed when the invoice waits for a fix.</p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {FIELDS.map(({ name, label, type }) => (
          <div key={name} className="flex flex-col gap-1">
            <Label htmlFor={name}>
              {label}
              {unsure(name) && (
                <span className="ml-1 text-xs font-normal text-amber-700">
                  ({Math.round(confidence[name] * 100)}% sure)
                </span>
              )}
            </Label>
            <Input
              id={name}
              type={type ?? "text"}
              value={values[name]}
              disabled={!editable}
              className={unsure(name) && !confirmed.has(name) && values[name] === initial[name] ? "border-amber-400 bg-amber-50 dark:bg-amber-950" : ""}
              onChange={(event) => setValues({ ...values, [name]: event.target.value })}
            />
            {editable && unsure(name) && values[name] === initial[name] && (
              <label className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <input
                  type="checkbox"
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
        ))}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-muted-foreground">
            <tr>
              <th className="p-1">#</th>
              <th className="p-1">Description</th>
              <th className="p-1">Qty</th>
              <th className="p-1">Unit price</th>
              <th className="p-1">Line total</th>
            </tr>
          </thead>
          <tbody>
            {lines.map((line, index) => (
              <tr key={index}>
                <td className="p-1 text-muted-foreground">{index + 1}</td>
                {(["description", "qty", "unit_price", "line_total"] as const).map((key) => (
                  <td key={key} className="p-1">
                    <Input
                      aria-label={`Line ${index + 1} ${key.replace("_", " ")}`}
                      value={line[key]}
                      disabled={!editable}
                      inputMode={key === "description" ? undefined : "decimal"}
                      onChange={(event) =>
                        setLines(lines.map((row, i) => (i === index ? { ...row, [key]: event.target.value } : row)))
                      }
                    />
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {editable && (
        <div className="flex justify-end">
          <Button type="submit" disabled={!dirty || save.isPending}>
            {save.isPending ? "Saving…" : "Save and check again"}
          </Button>
        </div>
      )}
    </form>
  );
}
