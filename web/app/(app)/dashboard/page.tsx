"use client";

import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Clock,
  Cpu,
  Download,
  FileText,
  Zap,
  type LucideIcon,
} from "lucide-react";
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

type TileTone = "default" | "warning" | "success" | "danger";

const ICON_TONE: Record<TileTone, string> = {
  default: "bg-blue-50 text-blue-700 ring-blue-200/70",
  warning: "bg-amber-50 text-amber-700 ring-amber-200/70",
  success: "bg-emerald-50 text-emerald-700 ring-emerald-200/70",
  danger: "bg-rose-50 text-rose-700 ring-rose-200/70",
};

function Tile({
  label,
  value,
  detail,
  icon: Icon,
  tone = "default",
  progress,
}: {
  label: string;
  value: string;
  detail?: string;
  icon: LucideIcon;
  tone?: TileTone;
  progress?: number;
}) {
  return (
    <Card size="sm" className="relative">
      <CardContent className="flex flex-col gap-2">
        <div className="flex items-center justify-between gap-2">
          <p className="text-xs font-medium text-muted-foreground">{label}</p>
          <span
            className={`flex size-7 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset ${ICON_TONE[tone]}`}
            aria-hidden="true"
          >
            <Icon className="size-3.5" />
          </span>
        </div>
        <p className="text-2xl font-semibold tracking-tight text-foreground tabular-nums">
          {value}
        </p>
        {typeof progress === "number" && (
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted" aria-hidden="true">
            <div
              className={`h-full rounded-full transition-all ${
                progress >= 100
                  ? "bg-rose-600"
                  : progress >= 80
                    ? "bg-amber-500"
                    : "bg-emerald-600"
              }`}
              style={{ width: `${Math.min(100, Math.max(0, progress))}%` }}
            />
          </div>
        )}
        {detail && <p className="text-xs text-muted-foreground">{detail}</p>}
      </CardContent>
    </Card>
  );
}

function Tiles({ data }: { data: Dashboard }) {
  const counts = data.counts_by_status;
  const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
  const attention = (counts.EXCEPTION ?? 0) + (counts.NEEDS_MANUAL ?? 0);
  const waiting = counts.PENDING_APPROVAL ?? 0;
  const cost = Number(data.ai_cost_month);
  const budget = Number(data.ai_budget_month);
  const overBudget = cost > budget;
  const budgetPct = budget > 0 ? (cost / budget) * 100 : 0;

  return (
    <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-5">
      <Tile
        label="Invoices"
        value={String(total)}
        detail={`${counts.PAID ?? 0} paid · ${counts.APPROVED_FOR_PAYMENT ?? 0} approved`}
        icon={FileText}
      />
      <Tile
        label="Need attention"
        value={String(attention)}
        detail={`${waiting} waiting for approval`}
        icon={AlertTriangle}
        tone={attention > 0 ? "warning" : "success"}
      />
      <Tile
        label="Average cycle time"
        value={data.avg_cycle_hours === null ? "—" : `${data.avg_cycle_hours} h`}
        detail="received to approved"
        icon={Clock}
      />
      <Tile
        label="Touchless rate"
        value={data.touchless_rate === null ? "—" : percent(data.touchless_rate)}
        detail={`${data.touchless_matched} of ${data.touchless_extracted} with no edits`}
        icon={Zap}
        tone="success"
      />
      <Tile
        label="AI cost this month"
        value={money(data.ai_cost_month)}
        detail={`${overBudget ? "Over" : "Within"} the ${money(data.ai_budget_month)} budget`}
        icon={Cpu}
        tone={overBudget ? "danger" : "default"}
        progress={budgetPct}
      />
    </div>
  );
}

function Urgent({ data }: { data: Dashboard }) {
  return (
    <Card>
      <CardHeader className="border-b border-border/60 pb-3">
        <div className="flex items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-sm font-semibold">
            Urgent invoices
            {data.urgent.length > 0 && (
              <span className="rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200 tabular-nums">
                {data.urgent.length}
              </span>
            )}
          </CardTitle>
          <Link href="/invoices" className="text-xs font-medium text-primary hover:underline">
            View all
          </Link>
        </div>
      </CardHeader>
      <CardContent className="pt-2">
        {data.urgent.length === 0 ? (
          <p className="py-12 text-center text-sm text-muted-foreground">
            No open invoice is marked urgent.
          </p>
        ) : (
          <div className="overflow-hidden rounded-lg border">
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
                      <Link
                        href={`/invoices/${invoice.id}`}
                        className="font-mono text-xs font-medium text-primary hover:underline"
                      >
                        {invoice.invoice_number ?? "No number"}
                      </Link>
                      <p className="text-xs text-muted-foreground">{invoice.vendor}</p>
                    </TableCell>
                    <TableCell className="text-xs text-amber-800 font-medium">
                      {day(invoice.due_date)}
                    </TableCell>
                    <TableCell>
                      <StatusBadge status={invoice.status} />
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs font-medium tabular-nums">
                      {money(invoice.total)}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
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
            <Download aria-hidden="true" /> {item.label} CSV
          </Button>
        ))}
      </PageHeader>
      {isError && (
        <p className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          The dashboard could not be loaded.
        </p>
      )}
      {!data ? (
        <div className="grid gap-4">
          <div className="grid gap-3.5 sm:grid-cols-2 lg:grid-cols-5">
            {Array.from({ length: 5 }, (_, i) => (
              <Skeleton key={i} className="h-28 w-full rounded-xl" />
            ))}
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Skeleton className="h-80 w-full rounded-xl" />
            <Skeleton className="h-80 w-full rounded-xl" />
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-5" data-testid="dashboard">
          <Tiles data={data} />
          <div className="grid gap-5 lg:grid-cols-2">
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
          <div className="grid gap-5 lg:grid-cols-2">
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
