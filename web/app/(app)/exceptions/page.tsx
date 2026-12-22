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
      <PageHeader title="Exceptions" description="Urgent first, then by due date." />
      {isPending ? (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 3 }, (_, i) => (
            <Skeleton key={i} className="h-32 w-full" />
          ))}
        </div>
      ) : !data || data.length === 0 ? (
        <EmptyState title="No open exceptions">Every invoice matched its purchase order.</EmptyState>
      ) : (
        <ul className="flex flex-col gap-3">
          {data.map(({ invoice, exceptions, actions }) => (
            <li key={invoice.id}>
              <Card>
                <CardHeader>
                  <CardTitle className="flex flex-wrap items-center gap-2">
                    {invoice.is_urgent && <AlertTriangle className="size-4 text-amber-600" aria-label="Urgent" />}
                    <Link href={`/invoices/${invoice.id}`} className="hover:underline">
                      {invoice.vendor_name ?? "Unknown vendor"} · {invoice.invoice_number ?? "no number"}
                    </Link>
                    <span className="text-sm font-normal text-muted-foreground">
                      {money(invoice.total, invoice.currency)} · due {day(invoice.due_date)}
                    </span>
                    <StatusBadge status={invoice.status} />
                  </CardTitle>
                </CardHeader>
                <CardContent className="flex flex-col gap-3">
                  <div className="flex flex-wrap gap-2">
                    {exceptions.map((item) => (
                      <span key={item.id} className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
                        {words(item.reason_code)}
                      </span>
                    ))}
                  </div>
                  {exceptions
                    .filter((item) => item.ai_summary)
                    .slice(0, 2)
                    .map((item) => (
                      <p key={item.id} className="text-sm">
                        <span className="mr-1 rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold text-violet-900">AI</span>
                        {item.ai_summary}
                      </p>
                    ))}
                  <DecisionBar
                    invoiceId={invoice.id}
                    total={invoice.total}
                    currency={invoice.currency}
                    pending={{ type: "exception_decision" }}
                    actions={actions}
                    onFix={() => router.push(`/invoices/${invoice.id}`)}
                  />
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
