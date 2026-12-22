"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";

import { Bars, ChartCard, Columns, Trend } from "@/components/charts";
import { PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { api, must, type Schemas } from "@/lib/api";
import { downloadFile } from "@/lib/download";
import { day, money, percent, words } from "@/lib/format";

type Dashboard = Schemas["Dashboard"];

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

function monthName(key: string): string {
  const [year, month] = key.split("-");
  return `${MONTHS[Number(month) - 1] ?? month} ${year?.slice(2)}`;
}

function Tile({ label, value, detail }: { label: string; value: string; detail?: string }) {
  return (
    <Card size="sm">
      <CardContent>
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
        <p className="mt-1 text-2xl font-semibold tabular-nums">{value}</p>
        {detail && <p className="mt-0.5 text-xs text-muted-foreground">{detail}</p>}
      </CardContent>
    </Card>
  );
}

function Tiles({ data }: { data: Dashboard }) {
  const counts = data.counts_by_status;
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const waiting = counts.PENDING_APPROVAL ?? 0;
  const overBudget = Number(data.ai_cost_month) > Number(data.ai_budget_month);
  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <Tile label="Invoices" value={String(total)} detail={`${counts.PAID ?? 0} paid`} />
      <Tile
        label="Need attention"
        value={String((counts.EXCEPTION ?? 0) + (counts.NEEDS_MANUAL ?? 0))}
        detail={`${waiting} waiting for approval`}
      />
      <Tile
        label="Average cycle time"
        value={data.avg_cycle_hours === null ? "—" : `${data.avg_cycle_hours} h`}
        detail="received to approved for payment"
      />
      <Tile
        label="Touchless rate"
        value={data.touchless_rate === null ? "—" : percent(data.touchless_rate)}
        detail={`${data.touchless_matched} of ${data.touchless_extracted} matched with no edits`}
      />
      <Tile
        label="AI cost this month"
        value={money(data.ai_cost_month)}
        detail={`${overBudget ? "Over" : "Within"} the ${money(data.ai_budget_month)} budget`}
      />
    </div>
  );
}

function Urgent({ data }: { data: Dashboard }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Urgent invoices</CardTitle>
      </CardHeader>
      <CardContent>
        {data.urgent.length === 0 ? (
          <p className="text-sm text-muted-foreground">No open invoice is marked urgent.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Invoice</TableHead>
                <TableHead>Due</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Total</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.urgent.map((invoice) => (
                <TableRow key={invoice.id}>
                  <TableCell>
                    <Link href={`/invoices/${invoice.id}`} className="font-medium hover:underline">
                      {invoice.invoice_number ?? "No number"}
                    </Link>
                    <p className="text-xs text-muted-foreground">{invoice.vendor}</p>
                  </TableCell>
                  <TableCell>{day(invoice.due_date)}</TableCell>
                  <TableCell>
                    <StatusBadge status={invoice.status} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{money(invoice.total)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  );
}

const DOWNLOADS = [
  { path: "reports/aging?format=csv", file: "aging", label: "Aging" },
  { path: "reports/exceptions?format=csv", file: "exceptions", label: "Exceptions" },
  { path: "reports/vendors?format=csv", file: "vendors", label: "Vendors" },
];

export default function DashboardPage() {
  const { data, isError } = useQuery({
    queryKey: ["dashboard"],
    queryFn: async () => must(await api.GET("/reports/dashboard")),
    refetchInterval: 60_000,
  });
  const today = new Date().toISOString().slice(0, 10);
  return (
    <>
      <PageHeader title="Dashboard" description="The accounts payable picture at a glance.">
        {DOWNLOADS.map((item) => (
          <Button
            key={item.file}
            variant="outline"
            size="sm"
            onClick={() => downloadFile(item.path, `${item.file}-${today}.csv`)}
          >
            <Download /> {item.label} CSV
          </Button>
        ))}
      </PageHeader>
      {isError && <p className="text-sm text-destructive">The dashboard could not be loaded.</p>}
      {!data ? (
        <div className="grid gap-3">
          <Skeleton className="h-24 w-full" />
          <Skeleton className="h-72 w-full" />
        </div>
      ) : (
        <div className="flex flex-col gap-4" data-testid="dashboard">
          <Tiles data={data} />
          <div className="grid gap-4 lg:grid-cols-2">
            {(() => {
              const points = Object.entries(data.exceptions_by_reason).map(([code, count]) => ({
                label: words(code),
                value: count,
              }));
              return (
                <ChartCard
                  title={`Exceptions by reason, last ${data.exception_days} days`}
                  points={points}
                  valueLabel="Exceptions"
                  empty="No exceptions in this period."
                >
                  <Bars points={points} valueLabel="Exceptions" />
                </ChartCard>
              );
            })()}
            {(() => {
              const points = data.aging.map((bucket) => ({
                label: `${bucket.bucket} days`,
                value: bucket.count,
                note: money(bucket.amount),
              }));
              return (
                <ChartCard
                  title="Unpaid invoices by days past due"
                  points={points}
                  valueLabel="Invoices"
                  empty="No unpaid invoices."
                >
                  <Columns points={points} valueLabel="Invoices" />
                </ChartCard>
              );
            })()}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            {(() => {
              const points = data.monthly_volume.map((month) => ({
                label: monthName(month.month),
                value: month.count,
              }));
              return (
                <ChartCard
                  title="Invoices received per month"
                  points={points}
                  valueLabel="Invoices"
                  empty="No invoices yet."
                >
                  <Trend points={points} valueLabel="Invoices" />
                </ChartCard>
              );
            })()}
            <Urgent data={data} />
          </div>
        </div>
      )}
    </>
  );
}
