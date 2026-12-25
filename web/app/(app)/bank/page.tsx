"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FileUp, Loader2 } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { toast } from "sonner";

import { GuardedButton } from "@/components/guarded-button";
import { EmptyState, PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, must, type Schemas, toApiError } from "@/lib/api";
import { day, moment, money, words } from "@/lib/format";

type Statement = Schemas["StatementDetail"];
type Line = Schemas["BankLineOut"];
type Option = Schemas["MatchOption"];
type Brief = Schemas["InvoiceBrief"];

const KIND: Record<string, string> = {
  reference: "Amount and reference",
  date_window: "Amount and date",
  combined: "Several invoices",
  ai: "Assistant",
};

function AiBadge() {
  return (
    <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-indigo-800 ring-1 ring-inset ring-indigo-200">
      AI
    </span>
  );
}

function Invoices({ invoices }: { invoices: Brief[] }) {
  return (
    <ul className="flex flex-col gap-1">
      {invoices.map((invoice) => (
        <li key={invoice.id} className="text-sm">
          <Link
            href={`/invoices/${invoice.id}`}
            className="font-mono text-xs font-medium text-primary hover:underline"
          >
            {invoice.invoice_number ?? "No number"}
          </Link>{" "}
          <span className="text-xs text-muted-foreground">
            {invoice.vendor} ·{" "}
            <span className="font-mono text-foreground">{money(invoice.total, "USD")}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function LineCells({ line }: { line: Line }) {
  return (
    <>
      <TableCell className="whitespace-nowrap text-muted-foreground">{day(line.txn_date)}</TableCell>
      <TableCell className="text-right font-mono text-xs font-semibold text-foreground tabular-nums">
        {money(line.amount, "USD")}
      </TableCell>
      <TableCell>
        <p className="text-sm font-medium text-foreground">{line.reference || "—"}</p>
        <p className="text-xs text-muted-foreground">{line.counterparty}</p>
      </TableCell>
    </>
  );
}

function useMatchDecision(statementId: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (args: { line: Line; action: "confirm" | "reject"; invoiceIds?: string[] }) => {
      const params = { path: { txn_id: args.line.id } };
      if (args.action === "confirm") {
        return must(
          await api.POST("/bank/matches/{txn_id}/confirm", {
            params,
            body: { invoice_ids: args.invoiceIds ?? null },
          }),
        );
      }
      return must(await api.POST("/bank/matches/{txn_id}/reject", { params, body: { reason: "" } }));
    },
    onSuccess: (line) => {
      toast.success(
        line.status === "matched" ? "Match confirmed: the invoices are paid" : "Suggestion rejected",
      );
      void client.invalidateQueries({ queryKey: ["bank", statementId] });
      void client.invalidateQueries({ queryKey: ["reconciliation-report"] });
    },
  });
}

function SuggestedRow({ line, statement }: { line: Line; statement: Statement }) {
  const decide = useMatchDecision(statement.id);
  const busy = statement.processing || !statement.waiting;
  const option = {
    action: "confirm",
    allowed: !busy,
    reason: busy ? "Still matching this statement; try again in a moment" : null,
  };
  return (
    <TableRow>
      <LineCells line={line} />
      <TableCell>
        <div className="flex flex-col gap-2.5">
          {line.options.map((choice: Option) => (
            <div
              key={choice.invoice_ids.join()}
              className="flex items-start justify-between gap-3 rounded-lg border border-border/70 bg-background/60 p-2.5"
            >
              <div className="min-w-0">
                <p className="mb-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                  {line.source === "ai" && <AiBadge />}
                  <span className="font-medium text-foreground">
                    {KIND[choice.kind] ?? words(choice.kind)}
                  </span>
                  <span>— {choice.reason}</span>
                </p>
                <Invoices invoices={choice.invoices} />
              </div>
              <GuardedButton
                option={option}
                size="sm"
                disabled={decide.isPending}
                onClick={() =>
                  decide.mutate({ line, action: "confirm", invoiceIds: choice.invoice_ids })
                }
              >
                Confirm
              </GuardedButton>
            </div>
          ))}
        </div>
      </TableCell>
      <TableCell className="text-right">
        <GuardedButton
          option={option}
          size="sm"
          variant="outline"
          disabled={decide.isPending}
          onClick={() => decide.mutate({ line, action: "reject" })}
        >
          Reject
        </GuardedButton>
      </TableCell>
    </TableRow>
  );
}

function LineTable({ head, children }: { head: string[]; children: React.ReactNode }) {
  return (
    <div className="overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
      <Table>
        <TableHeader>
          <TableRow>
            {head.map((label, index) => (
              <TableHead
                key={label}
                className={index === 1 || label === "Decision" ? "text-right" : undefined}
              >
                {label}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>{children}</TableBody>
      </Table>
    </div>
  );
}

function StatementLines({ statement }: { statement: Statement }) {
  const [tab, setTab] = useState("suggested");
  const matched = statement.lines.filter((line) => line.status === "matched");
  const suggested = statement.lines.filter((line) => line.status === "suggested");
  const unmatched = statement.lines.filter((line) => line.status === "unmatched");
  return (
    <Tabs value={tab} onValueChange={(value) => setTab(String(value))}>
      <TabsList className="mb-2">
        <TabsTrigger value="matched">Matched ({matched.length})</TabsTrigger>
        <TabsTrigger value="suggested">Suggested ({suggested.length})</TabsTrigger>
        <TabsTrigger value="unmatched">Unmatched ({unmatched.length})</TabsTrigger>
      </TabsList>
      <TabsContent value="matched">
        {matched.length === 0 ? (
          <EmptyState title="No matched lines yet" />
        ) : (
          <LineTable head={["Date", "Amount", "Reference", "Paid invoices"]}>
            {matched.map((line) => (
              <TableRow key={line.id}>
                <LineCells line={line} />
                <TableCell>
                  <p className="mb-1 flex items-center gap-1.5 text-xs text-muted-foreground">
                    {line.source === "ai" && <AiBadge />}
                    {line.source === "code" &&
                    line.options.length === 1 &&
                    line.options[0].kind === "reference"
                      ? "Matched automatically"
                      : "Confirmed by a person"}
                  </p>
                  <Invoices invoices={line.matched} />
                </TableCell>
              </TableRow>
            ))}
          </LineTable>
        )}
      </TabsContent>
      <TabsContent value="suggested">
        {suggested.length === 0 ? (
          <EmptyState title="Nothing to confirm">
            {statement.processing && "Still matching: suggestions appear here."}
          </EmptyState>
        ) : (
          <LineTable head={["Date", "Amount", "Reference", "Suggested match", "Decision"]}>
            {suggested.map((line) => (
              <SuggestedRow key={line.id} line={line} statement={statement} />
            ))}
          </LineTable>
        )}
      </TabsContent>
      <TabsContent value="unmatched">
        {unmatched.length === 0 ? (
          <EmptyState title="No unmatched lines" />
        ) : (
          <LineTable head={["Date", "Amount", "Reference", "Note"]}>
            {unmatched.map((line) => (
              <TableRow key={line.id}>
                <LineCells line={line} />
                <TableCell className="text-xs text-muted-foreground">
                  {line.rejected
                    ? "A suggestion was rejected"
                    : Number(line.amount) > 0
                      ? "Money in: not an invoice payment"
                      : "No approved invoice has exactly this amount"}
                </TableCell>
              </TableRow>
            ))}
          </LineTable>
        )}
      </TabsContent>
    </Tabs>
  );
}

function Report() {
  const { data } = useQuery({
    queryKey: ["reconciliation-report"],
    queryFn: async () => must(await api.GET("/reports/reconciliation")),
    refetchInterval: 30_000,
  });
  if (!data) return <Skeleton className="h-44 w-full rounded-xl" />;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card>
        <CardHeader className="border-b border-border/60 pb-3">
          <CardTitle className="text-sm font-semibold">
            Unmatched payments ({data.unmatched_debits.length})
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-2">
          {data.unmatched_debits.length === 0 ? (
            <p className="text-sm text-muted-foreground">Every payment out is matched.</p>
          ) : (
            <ul className="divide-y text-sm">
              {data.unmatched_debits.slice(0, 8).map((debit) => (
                <li key={debit.id} className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
                  <span className="truncate text-foreground">
                    <span className="text-xs text-muted-foreground">{day(debit.txn_date)}</span> ·{" "}
                    {debit.counterparty || debit.reference || "—"}
                  </span>
                  <span className="font-mono text-xs font-medium tabular-nums">
                    {money(debit.amount, "USD")}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader className="border-b border-border/60 pb-3">
          <CardTitle className="text-sm font-semibold">
            Approved, unpaid after {data.unpaid_after_days} days ({data.unpaid_approved.length})
          </CardTitle>
        </CardHeader>
        <CardContent className="pt-2">
          {data.unpaid_approved.length === 0 ? (
            <p className="text-sm text-muted-foreground">No approved invoice is waiting too long.</p>
          ) : (
            <ul className="divide-y text-sm">
              {data.unpaid_approved.slice(0, 8).map((invoice) => (
                <li key={invoice.id} className="flex items-center justify-between gap-3 py-2 first:pt-0 last:pb-0">
                  <Link
                    href={`/invoices/${invoice.id}`}
                    className="truncate text-foreground transition-colors hover:text-primary hover:underline"
                  >
                    <span className="font-mono text-xs font-medium">{invoice.invoice_number}</span> ·{" "}
                    {invoice.vendor}
                  </Link>
                  <span className="whitespace-nowrap font-mono text-xs tabular-nums">
                    {money(invoice.total, "USD")}{" "}
                    <span className="text-amber-800">· {invoice.days_waiting} days</span>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
      <p className="text-xs text-muted-foreground lg:col-span-2">
        Bank lines summary:{" "}
        {Object.entries(data.lines_by_status)
          .map(([status, count]) => `${count} ${status}`)
          .join(", ") || "none yet"}
      </p>
    </div>
  );
}

function UploadButton({ onDone }: { onDone: (id: string) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [pending, setPending] = useState(false);
  async function send(file: File) {
    setPending(true);
    try {
      const body = new FormData();
      body.append("file", file);
      const response = await fetch("/api/proxy/bank/statements", { method: "POST", body });
      if (!response.ok) {
        const error = await toApiError(response);
        toast.error(`${file.name}: ${error.message}`);
        return;
      }
      const statement = (await response.json()) as Schemas["StatementOut"];
      toast.success(`${statement.row_count} lines imported; matching now`);
      onDone(statement.id);
    } finally {
      setPending(false);
      if (input.current) input.current.value = "";
    }
  }
  return (
    <>
      <input
        ref={input}
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        aria-label="Bank statement CSV"
        data-testid="bank-input"
        onChange={(event) => {
          const file = event.target.files?.[0];
          if (file) void send(file);
        }}
      />
      <Button disabled={pending} onClick={() => input.current?.click()}>
        <FileUp aria-hidden="true" /> {pending ? "Importing…" : "Import bank CSV"}
      </Button>
    </>
  );
}

export default function BankPage() {
  const client = useQueryClient();
  const [chosen, setChosen] = useState<string | null>(null);
  const statements = useQuery({
    queryKey: ["bank-statements"],
    queryFn: async () => must(await api.GET("/bank/statements")),
  });
  const statementId = chosen ?? statements.data?.[0]?.id ?? null;
  const detail = useQuery({
    queryKey: ["bank", statementId],
    enabled: statementId !== null,
    queryFn: async () =>
      must(
        await api.GET("/bank/statements/{statement_id}", {
          params: { path: { statement_id: statementId! } },
        }),
      ),
    refetchInterval: (query) => (query.state.data?.processing ? 2_000 : 15_000),
  });

  return (
    <>
      <PageHeader
        title="Bank reconciliation"
        description="Code matches exact amounts; you confirm every match it is not sure of. Confirmed invoices become paid."
      >
        <UploadButton
          onDone={(id) => {
            setChosen(id);
            void client.invalidateQueries({ queryKey: ["bank-statements"] });
          }}
        />
      </PageHeader>
      <div className="flex flex-col gap-6">
        {statements.isPending ? (
          <Skeleton className="h-52 w-full rounded-xl" />
        ) : !statementId ? (
          <EmptyState title="No bank statement yet">
            Import a CSV with the columns date, amount, reference and counterparty.
          </EmptyState>
        ) : (
          <section className="flex flex-col gap-3.5">
            <div className="flex flex-wrap items-center gap-3">
              <Select value={statementId} onValueChange={(value) => value && setChosen(String(value))}>
                <SelectTrigger className="w-auto min-w-80 bg-card" aria-label="Bank statement">
                  <SelectValue>
                    {(value: string) => {
                      const found = statements.data?.find((s) => s.id === value);
                      return found
                        ? `${found.filename} · ${moment(found.created_at)}`
                        : "Choose a statement";
                    }}
                  </SelectValue>
                </SelectTrigger>
                <SelectContent>
                  {statements.data?.map((statement) => (
                    <SelectItem key={statement.id} value={statement.id}>
                      {statement.filename} · {moment(statement.created_at)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {detail.data?.processing && (
                <span
                  className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-1 text-xs font-medium text-blue-700 ring-1 ring-inset ring-blue-200"
                  data-testid="bank-processing"
                >
                  <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                  Matching…
                </span>
              )}
            </div>
            {detail.data ? (
              <StatementLines statement={detail.data} />
            ) : (
              <Skeleton className="h-52 w-full rounded-xl" />
            )}
          </section>
        )}
        <section className="flex flex-col gap-3 border-t border-border/70 pt-5">
          <h2 className="text-base font-semibold text-foreground">Reconciliation report</h2>
          <Report />
        </section>
      </div>
    </>
  );
}
