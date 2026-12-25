"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { DecisionBar } from "@/components/decision-bar";
import { EmptyState, PageHeader } from "@/components/page-header";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { api, must } from "@/lib/api";
import { day, money, words } from "@/lib/format";

export default function ExceptionsPage() {
  const router = useRouter();
  const { data, isPending } = useQuery({
    queryKey: ["exceptions", "queue"],
    queryFn: async () => must(await api.GET("/exceptions/queue")),
    refetchInterval: 10_000,
  });

  return (
    <>
      <PageHeader
        title="Exceptions"
        description={
          data
            ? `${data.length} open exceptions — urgent first, then by due date.`
            : "Urgent first, then by due date."
        }
      />
      {isPending ? (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-36 w-full rounded-xl" />
          ))}
        </div>
      ) : !data || data.length === 0 ? (
        <EmptyState title="No open exceptions">Every invoice matched its purchase order.</EmptyState>
      ) : (
        <ul className="flex flex-col gap-4">
          {data.map(({ invoice, exceptions, actions }) => (
            <li key={invoice.id}>
              <Card
                className={
                  invoice.is_urgent ? "border-l-[3px] border-l-amber-500" : undefined
                }
              >
                <CardHeader className="border-b border-border/60 pb-3">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                      {invoice.is_urgent && (
                        <AlertTriangle
                          className="size-4 shrink-0 text-amber-600"
                          aria-label="Urgent"
                        />
                      )}
                      <Link
                        href={`/invoices/${invoice.id}`}
                        className="font-semibold text-foreground transition-colors hover:text-primary hover:underline"
                      >
                        {invoice.vendor_name ?? "Unknown vendor"} ·{" "}
                        <span className="font-mono text-sm">
                          {invoice.invoice_number ?? "no number"}
                        </span>
                      </Link>
                      <StatusBadge status={invoice.status} />
                    </CardTitle>
                    <div className="flex items-center gap-3 text-xs text-muted-foreground">
                      <span>Due {day(invoice.due_date)}</span>
                      <span className="font-mono text-sm font-semibold text-foreground tabular-nums">
                        {money(invoice.total, invoice.currency)}
                      </span>
                    </div>
                  </div>
                </CardHeader>
                <CardContent className="flex flex-col gap-3.5 pt-1">
                  <div className="flex flex-wrap gap-1.5">
                    {exceptions.map((item) => (
                      <span
                        key={item.id}
                        className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200"
                      >
                        {words(item.reason_code)}
                      </span>
                    ))}
                  </div>
                  {exceptions.some((item) => item.ai_summary) && (
                    <div className="flex flex-col gap-2 rounded-lg border border-indigo-200/70 bg-indigo-50/40 px-3.5 py-3">
                      {exceptions
                        .filter((item) => item.ai_summary)
                        .slice(0, 2)
                        .map((item) => (
                          <p key={item.id} className="text-sm leading-relaxed text-foreground">
                            <span className="mr-2 inline-block rounded bg-indigo-100 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-indigo-900 ring-1 ring-inset ring-indigo-200">
                              AI
                            </span>
                            {item.ai_summary}
                          </p>
                        ))}
                    </div>
                  )}
                  <div className="pt-0.5">
                    <DecisionBar
                      invoiceId={invoice.id}
                      total={invoice.total}
                      currency={invoice.currency}
                      pending={{ type: "exception_decision" }}
                      actions={actions}
                      onFix={() => router.push(`/invoices/${invoice.id}`)}
                    />
                  </div>
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
