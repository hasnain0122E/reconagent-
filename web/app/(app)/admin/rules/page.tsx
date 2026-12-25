"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { useUser } from "@/components/user-context";
import { api, must, type Schemas } from "@/lib/api";

type Settings = Schemas["RuleSettings"];
type Key = keyof Settings;

type Field = { key: Key; label: string; hint: string };

const GROUPS: { title: string; fields: Field[] }[] = [
  {
    title: "Matching tolerances",
    fields: [
      { key: "price_tolerance_pct", label: "Price tolerance (fraction)", hint: "R-15 · 0.02 = 2% per unit" },
      { key: "price_tolerance_abs", label: "Price tolerance (amount)", hint: "R-15 · Per unit; smaller cap applies" },
      { key: "total_tolerance_pct", label: "Total tolerance (fraction)", hint: "R-17 · Fraction of expected total" },
      { key: "total_tolerance_abs", label: "Total tolerance (amount)", hint: "R-17 · Absolute cap" },
      { key: "po_required_over", label: "PO required over", hint: "R-14 · Invoices above this need a PO" },
    ],
  },
  {
    title: "Approval & duplicate controls",
    fields: [
      { key: "approver_limit", label: "Approver limit", hint: "R-29 · Default max for approvers" },
      { key: "dual_approval_over", label: "Two approvals over", hint: "SD-2 · Needs approver then manager" },
      { key: "near_dup_days", label: "Near-duplicate window (days)", hint: "R-13 · Date window for similar invoices" },
    ],
  },
  {
    title: "Bank, disputes & AI budget",
    fields: [
      { key: "bank_date_window_days", label: "Bank date window (days)", hint: "R-32 · Payment date matching window" },
      { key: "unpaid_alert_days", label: "Unpaid alert (days)", hint: "R-34 · Flag approved invoices unpaid after" },
      { key: "max_dispute_emails", label: "Max dispute emails", hint: "R-27 · Escalate to manager after limit" },
      { key: "monthly_ai_budget_usd", label: "Monthly AI budget (USD)", hint: "G-15 · 80% small model, 100% pause" },
    ],
  },
];

const ALL_FIELDS = GROUPS.flatMap((group) => group.fields);

function Form({ settings }: { settings: Settings }) {
  const user = useUser();
  const client = useQueryClient();
  const start = Object.fromEntries(ALL_FIELDS.map(({ key }) => [key, String(settings[key] ?? "")]));
  const [values, setValues] = useState<Record<string, string>>(start);
  const changed = ALL_FIELDS.filter(({ key }) => values[key] !== start[key]);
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
      className="flex max-w-4xl flex-col gap-5"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate();
      }}
    >
      {GROUPS.map((group) => (
        <Card key={group.title}>
          <CardHeader className="border-b border-border/60 pb-3">
            <CardTitle className="text-sm font-semibold">{group.title}</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 pt-2 sm:grid-cols-2">
            {group.fields.map(({ key, label, hint }) => (
              <div key={key} className="flex flex-col gap-1.5">
                <Label htmlFor={key} className="text-xs text-muted-foreground">
                  {label}
                </Label>
                <Input
                  id={key}
                  inputMode="decimal"
                  className="font-mono text-sm"
                  value={values[key]}
                  disabled={!isAdmin}
                  onChange={(event) => setValues({ ...values, [key]: event.target.value })}
                />
                <p className="text-xs text-muted-foreground">{hint}</p>
              </div>
            ))}
          </CardContent>
        </Card>
      ))}
      {isAdmin && (
        <div className="flex justify-end">
          <Button type="submit" disabled={changed.length === 0 || save.isPending}>
            {save.isPending ? "Saving…" : `Save ${changed.length || ""} changes`.replace("  ", " ")}
          </Button>
        </div>
      )}
    </form>
  );
}

export default function RulesPage() {
  const { data } = useQuery({
    queryKey: ["settings"],
    queryFn: async () => must(await api.GET("/settings")),
  });
  return (
    <>
      <PageHeader
        title="Rules"
        description="Tolerances, approval thresholds, and spending limits enforced deterministically in Python."
      />
      {data ? (
        <Form key={JSON.stringify(data)} settings={data} />
      ) : (
        <Skeleton className="h-96 w-full rounded-xl" />
      )}
    </>
  );
}
