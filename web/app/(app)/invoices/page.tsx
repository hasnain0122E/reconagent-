"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle, RotateCcw } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EmptyState, PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, must } from "@/lib/api";
import type { paths } from "@/lib/api-types";
import { day, money, words } from "@/lib/format";
import { STATUSES } from "@/lib/status";

type Query = NonNullable<paths["/invoices"]["get"]["parameters"]["query"]>;
type Status = NonNullable<Query["status"]>[number];
const PAGE_SIZE = 25;
const selectClass =
  "h-8 rounded-lg border border-input bg-background px-2.5 text-sm text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/40";

export default function InvoicesPage() {
  const [status, setStatus] = useState<Status | "">("");
  const [urgent, setUrgent] = useState(false);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [page, setPage] = useState(1);

  const query: Query = {
    page,
    page_size: PAGE_SIZE,
    ...(status ? { status: [status] } : {}),
    ...(urgent ? { urgent: true } : {}),
    ...(from ? { date_from: from } : {}),
    ...(to ? { date_to: to } : {}),
  };
  const { data, isPending } = useQuery({
    queryKey: ["invoices", query],
    queryFn: async () => must(await api.GET("/invoices", { params: { query } })),
    placeholderData: keepPreviousData,
  });
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;
  const reset = () => setPage(1);
  const hasFilters = Boolean(status || urgent || from || to);

  function clearFilters() {
    setStatus("");
    setUrgent(false);
    setFrom("");
    setTo("");
    setPage(1);
  }

  return (
    <>
      <PageHeader
        title="Invoices"
        description={data ? `${data.total} invoices in ledger` : "All vendor invoices and their current workflow state."}
      />

      <Card size="sm" className="mb-5">
        <CardContent className="flex flex-wrap items-end gap-3.5">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="status" className="text-xs text-muted-foreground">
              Status
            </Label>
            <select
              id="status"
              className={selectClass}
              value={status}
              onChange={(event) => {
                setStatus(event.target.value as Status | "");
                reset();
              }}
            >
              <option value="">All statuses</option>
              {STATUSES.map((value) => (
                <option key={value} value={value}>
                  {words(value)}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="from" className="text-xs text-muted-foreground">
              Invoice date from
            </Label>
            <Input
              id="from"
              type="date"
              value={from}
              onChange={(e) => {
                setFrom(e.target.value);
                reset();
              }}
            />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="to" className="text-xs text-muted-foreground">
              to
            </Label>
            <Input
              id="to"
              type="date"
              value={to}
              onChange={(e) => {
                setTo(e.target.value);
                reset();
              }}
            />
          </div>
          <label className="flex h-8 cursor-pointer items-center gap-2 rounded-lg border border-border bg-background px-3 text-sm transition-colors hover:bg-muted/50">
            <input
              type="checkbox"
              className="accent-primary"
              checked={urgent}
              onChange={(e) => {
                setUrgent(e.target.checked);
                reset();
              }}
            />
            Urgent only
          </label>
          {hasFilters && (
            <Button variant="ghost" size="sm" onClick={clearFilters} className="text-muted-foreground">
              <RotateCcw className="size-3.5" aria-hidden="true" /> Clear
            </Button>
          )}
        </CardContent>
      </Card>

      {isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-12 w-full rounded-lg" />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No invoices found">Upload invoices or change the filters.</EmptyState>
      ) : (
        <div className="overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Vendor</TableHead>
                <TableHead>Invoice no.</TableHead>
                <TableHead>Date</TableHead>
                <TableHead>Due</TableHead>
                <TableHead className="text-right">Total</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.items.map((invoice) => (
                <TableRow key={invoice.id}>
                  <TableCell className="font-medium">
                    <Link
                      href={`/invoices/${invoice.id}`}
                      className="text-foreground transition-colors hover:text-primary hover:underline"
                    >
                      {invoice.vendor_name ?? "Unknown vendor"}
                    </Link>
                  </TableCell>
                  <TableCell className="font-mono text-xs">
                    <span className="inline-flex items-center gap-1.5">
                      {invoice.is_urgent && (
                        <AlertTriangle
                          className="size-3.5 shrink-0 text-amber-600"
                          aria-label="Urgent"
                        />
                      )}
                      {invoice.invoice_number ?? "—"}
                    </span>
                  </TableCell>
                  <TableCell className="text-muted-foreground">{day(invoice.invoice_date)}</TableCell>
                  <TableCell className={invoice.is_urgent ? "font-medium text-amber-800" : "text-muted-foreground"}>
                    {day(invoice.due_date)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs font-medium tabular-nums">
                    {money(invoice.total, invoice.currency)}
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={invoice.status} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <div className="flex items-center justify-between border-t bg-slate-50/60 px-4 py-3 text-xs text-muted-foreground">
            <span>
              Page <strong className="font-medium text-foreground">{page}</strong> of{" "}
              <strong className="font-medium text-foreground">{pages}</strong>
            </span>
            <div className="flex items-center gap-2">
              <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
                Previous
              </Button>
              <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
                Next
              </Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
