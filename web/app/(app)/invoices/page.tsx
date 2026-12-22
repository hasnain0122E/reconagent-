"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { EmptyState, PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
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
const selectClass = "h-8 rounded-lg border bg-background px-2 text-sm";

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

  return (
    <>
      <PageHeader title="Invoices" description={data ? `${data.total} invoices` : undefined} />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <div className="flex flex-col gap-1">
          <Label htmlFor="status">Status</Label>
          <select
            id="status"
            className={selectClass}
            value={status}
            onChange={(event) => {
              setStatus(event.target.value as Status | "");
              reset();
            }}
          >
            <option value="">All</option>
            {STATUSES.map((value) => (
              <option key={value} value={value}>
                {words(value)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="from">Invoice date from</Label>
          <Input id="from" type="date" value={from} onChange={(e) => { setFrom(e.target.value); reset(); }} />
        </div>
        <div className="flex flex-col gap-1">
          <Label htmlFor="to">to</Label>
          <Input id="to" type="date" value={to} onChange={(e) => { setTo(e.target.value); reset(); }} />
        </div>
        <label className="flex h-8 items-center gap-2 text-sm">
          <input type="checkbox" checked={urgent} onChange={(e) => { setUrgent(e.target.checked); reset(); }} />
          Urgent only
        </label>
      </div>

      {isPending ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-10 w-full" />
          ))}
        </div>
      ) : !data || data.items.length === 0 ? (
        <EmptyState title="No invoices found">Upload invoices or change the filters.</EmptyState>
      ) : (
        <>
          <div className="rounded-lg border">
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
                      <Link href={`/invoices/${invoice.id}`} className="hover:underline">
                        {invoice.vendor_name ?? "Unknown vendor"}
                      </Link>
                    </TableCell>
                    <TableCell>
                      <span className="inline-flex items-center gap-1">
                        {invoice.is_urgent && (
                          <AlertTriangle className="size-4 text-amber-600" aria-label="Urgent" />
                        )}
                        {invoice.invoice_number ?? "—"}
                      </span>
                    </TableCell>
                    <TableCell>{day(invoice.invoice_date)}</TableCell>
                    <TableCell>{day(invoice.due_date)}</TableCell>
                    <TableCell className="text-right tabular-nums">
                      {money(invoice.total, invoice.currency)}
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={invoice.status} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <div className="mt-4 flex items-center justify-end gap-2 text-sm">
            <span className="text-muted-foreground">
              Page {page} of {pages}
            </span>
            <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </div>
        </>
      )}
    </>
  );
}
