"use client";

import { useQuery } from "@tanstack/react-query";
import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EmptyState, PageHeader } from "@/components/page-header";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, must } from "@/lib/api";
import { moment, money, words } from "@/lib/format";

const ALL = "all";
const AGENTS = ["extraction", "exception_analyst", "communication", "reconciliation", "insights"];

function costText(cost: string): string {
  return Number(cost) > 0 && Number(cost) < 0.01 ? `$${Number(cost).toFixed(4)}` : money(cost);
}

function Filter({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  onChange: (value: string) => void;
}) {
  return (
    <Select value={value} onValueChange={(next) => onChange(next ?? ALL)}>
      <SelectTrigger className="w-48 bg-card" aria-label={label}>
        <SelectValue>{value === ALL ? `All ${label.toLowerCase()}` : words(value)}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>All {label.toLowerCase()}</SelectItem>
        {options.map((option) => (
          <SelectItem key={option} value={option}>
            {words(option)}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}

export default function AgentRunsPage() {
  const [agent, setAgent] = useState(ALL);
  const [status, setStatus] = useState(ALL);
  const query = {
    agent: agent === ALL ? undefined : agent,
    status: status === ALL ? undefined : status,
  };
  const runs = useQuery({
    queryKey: ["agent-runs", query],
    queryFn: async () => must(await api.GET("/reports/agent-runs", { params: { query } })),
  });
  const everything = useQuery({
    queryKey: ["agent-runs", {}],
    queryFn: async () => must(await api.GET("/reports/agent-runs")),
  });
  const statuses = [...new Set(["ok", ...(everything.data ?? []).map((run) => run.status)])];

  return (
    <>
      <PageHeader
        title="Agent runs"
        description="Every model call: tokens, cost, status, and LangSmith trace links. Newest first, up to 500."
      >
        <Filter label="Agents" value={agent} options={AGENTS} onChange={setAgent} />
        <Filter label="Statuses" value={status} options={statuses} onChange={setStatus} />
      </PageHeader>
      {!runs.data ? (
        <Skeleton className="h-64 w-full rounded-xl" />
      ) : runs.data.length === 0 ? (
        <EmptyState title="No agent runs match these filters" />
      ) : (
        <div className="overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <Table data-testid="agent-runs">
            <TableHeader>
              <TableRow>
                <TableHead>Started</TableHead>
                <TableHead>Agent</TableHead>
                <TableHead>Model</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Tokens in</TableHead>
                <TableHead className="text-right">Tokens out</TableHead>
                <TableHead className="text-right">Cost</TableHead>
                <TableHead>Invoice</TableHead>
                <TableHead>Trace</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {runs.data.map((run) => (
                <TableRow key={run.id}>
                  <TableCell className="whitespace-nowrap text-xs text-muted-foreground">
                    {moment(run.started_at)}
                  </TableCell>
                  <TableCell>
                    <span className="font-medium text-foreground">{words(run.agent)}</span>
                    {run.graph && (
                      <span className="text-xs text-muted-foreground"> · {run.graph}</span>
                    )}
                  </TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">
                    {run.model}
                  </TableCell>
                  <TableCell>
                    <span
                      className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${
                        run.status === "ok"
                          ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                          : "bg-rose-50 text-rose-700 ring-rose-200"
                      }`}
                    >
                      {words(run.status)}
                    </span>
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    {run.tokens_in}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    {run.tokens_out}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs font-medium tabular-nums">
                    {costText(run.cost_usd)}
                  </TableCell>
                  <TableCell>
                    {run.invoice_id ? (
                      <Link
                        href={`/invoices/${run.invoice_id}`}
                        className="text-xs font-medium text-primary hover:underline"
                      >
                        Open
                      </Link>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                  <TableCell>
                    {run.trace_url ? (
                      <a
                        href={run.trace_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
                      >
                        Trace <ExternalLink className="size-3" aria-hidden="true" />
                      </a>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
