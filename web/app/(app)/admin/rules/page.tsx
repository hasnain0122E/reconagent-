"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useUser } from "@/components/user-context";
import { api, must, type Schemas } from "@/lib/api";

type Settings = Schemas["RuleSettings"];
type Key = keyof Settings;

const FIELDS: { key: Key; label: string; hint: string }[] = [
  { key: "price_tolerance_pct", label: "Price tolerance (fraction)", hint: "R-15. 0.02 = 2% per unit" },
  { key: "price_tolerance_abs", label: "Price tolerance (amount)", hint: "R-15. Per unit; the larger one applies" },
  { key: "total_tolerance_pct", label: "Total tolerance (fraction)", hint: "R-17" },
  { key: "total_tolerance_abs", label: "Total tolerance (amount)", hint: "R-17" },
  { key: "po_required_over", label: "PO required over", hint: "R-14" },
  { key: "approver_limit", label: "Approver limit", hint: "R-29" },
  { key: "dual_approval_over", label: "Two approvals over", hint: "SD-2" },
  { key: "near_dup_days", label: "Near-duplicate window (days)", hint: "R-13" },
  { key: "bank_date_window_days", label: "Bank date window (days)", hint: "R-32" },
  { key: "unpaid_alert_days", label: "Unpaid alert (days)", hint: "R-34" },
  { key: "max_dispute_emails", label: "Max dispute emails", hint: "R-27" },
  { key: "monthly_ai_budget_usd", label: "Monthly AI budget (USD)", hint: "G-15" },
];

function Form({ settings }: { settings: Settings }) {
  const user = useUser();
  const client = useQueryClient();
  const start = Object.fromEntries(FIELDS.map(({ key }) => [key, String(settings[key] ?? "")]));
  const [values, setValues] = useState<Record<string, string>>(start);
  const changed = FIELDS.filter(({ key }) => values[key] !== start[key]);
  const isAdmin = user.role === "admin";

  const save = useMutation({
    mutationFn: async () => {
      const body = Object.fromEntries(changed.map(({ key }) => [key, values[key]]));
      return must(await api.PUT("/settings", { body }));
    },
    onSuccess: (saved) => {
      client.setQueryData(["settings"], saved);
      toast.success("Rules saved. They apply to the next check.");
    },
  });

  return (
    <form
      className="flex max-w-3xl flex-col gap-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        {FIELDS.map(({ key, label, hint }) => (
          <div key={key} className="flex flex-col gap-1">
            <Label htmlFor={key}>{label}</Label>
            <Input
              id={key}
              inputMode="decimal"
              value={values[key]}
              disabled={!isAdmin}
              onChange={(event) => setValues({ ...values, [key]: event.target.value })}
            />
            <p className="text-xs text-muted-foreground">{hint}</p>
          </div>
        ))}
      </div>
      {isAdmin && (
        <div>
          <Button type="submit" disabled={changed.length === 0 || save.isPending}>
            {save.isPending ? "Saving…" : `Save ${changed.length || ""} changes`.replace("  ", " ")}
          </Button>
        </div>
      )}
    </form>
  );
}

export default function RulesPage() {
  const { data } = useQuery({ queryKey: ["settings"], queryFn: async () => must(await api.GET("/settings")) });
  return (
    <>
      <PageHeader title="Rules" description="Tolerances and limits used by the checks. Code applies them, never the AI." />
      {data ? <Form key={JSON.stringify(data)} settings={data} /> : <Skeleton className="h-96 w-full" />}
    </>
  );
}
