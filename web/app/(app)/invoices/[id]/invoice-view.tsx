"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft, FileText, Loader2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { DecisionBar } from "@/components/decision-bar";
import { optionFor } from "@/components/guarded-button";
import { StatusBadge } from "@/components/status-badge";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, must } from "@/lib/api";
import { day, money } from "@/lib/format";

import { AuditTab, EmailsTab, ExplanationTab } from "./detail-tabs";
import { FieldsTab } from "./fields-tab";
import { MatchingTab } from "./matching-tab";

const WORKING = new Set(["RECEIVED", "EXTRACTED", "MATCHED"]);

export function InvoiceView({ id }: { id: string }) {
  const [tab, setTab] = useState("fields");
  const { data: invoice, isPending } = useQuery({
    queryKey: ["invoice", id],
    queryFn: async () =>
      must(await api.GET("/invoices/{invoice_id}", { params: { path: { invoice_id: id } } })),
    // While the graph works on it, look again every few seconds.
    refetchInterval: (query) => {
      const data = query.state.data;
      if (!data) return false;
      return data.processing || (!data.pending_action && WORKING.has(data.status)) ? 2500 : false;
    },
  });

  if (isPending) {
    return (
      <div className="flex flex-col gap-4">
        <Skeleton className="h-24 w-full rounded-xl" />
        <div className="grid gap-5 lg:grid-cols-2">
          <Skeleton className="h-[72vh] w-full rounded-xl" />
          <Skeleton className="h-[72vh] w-full rounded-xl" />
        </div>
      </div>
    );
  }
  if (!invoice) return <p className="text-sm text-muted-foreground">Invoice not found.</p>;
  const pending = invoice.pending_action as { type?: string; draft_id?: string; message?: string } | null;
  const canEdit = optionFor(invoice.actions, "edit_fields")?.allowed ?? false;
  const isBusy = invoice.processing || (!pending && WORKING.has(invoice.status));

  return (
    <div className="flex flex-col gap-5">
      <Link
        href="/invoices"
        className="inline-flex w-fit items-center gap-1.5 text-xs font-medium text-muted-foreground transition-colors hover:text-foreground"
      >
        <ArrowLeft className="size-3.5" aria-hidden="true" /> Back to invoices
      </Link>

      <Card>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2.5">
                <h1 className="text-xl font-semibold tracking-tight text-foreground sm:text-2xl">
                  {invoice.vendor_name ?? "Unknown vendor"}
                </h1>
                {invoice.is_urgent && (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
                    <AlertTriangle className="size-3.5 text-amber-600" aria-label="Urgent" />
                    Urgent
                  </span>
                )}
                {isBusy && (
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-blue-50 px-2.5 py-0.5 text-xs font-medium text-blue-700 ring-1 ring-inset ring-blue-200">
                    <Loader2 className="size-3 animate-spin" aria-hidden="true" />
                    Processing
                  </span>
                )}
              </div>
              <dl className="mt-2 flex flex-wrap items-center gap-x-5 gap-y-1 text-xs text-muted-foreground">
                <div>
                  <dt className="inline">Invoice: </dt>
                  <dd className="inline font-mono font-medium text-foreground">
                    {invoice.invoice_number ?? "No number"}
                  </dd>
                </div>
                {invoice.po_number && (
                  <div>
                    <dt className="inline">PO: </dt>
                    <dd className="inline font-mono font-medium text-foreground">
                      {invoice.po_number}
                    </dd>
                  </div>
                )}
                <div>
                  <dt className="inline">Issued: </dt>
                  <dd className="inline text-foreground">{day(invoice.invoice_date)}</dd>
                </div>
                <div>
                  <dt className="inline">Due: </dt>
                  <dd className="inline text-foreground">{day(invoice.due_date)}</dd>
                </div>
              </dl>
            </div>
            <div className="flex flex-col items-end gap-1.5">
              <StatusBadge status={invoice.status} />
              <p className="font-mono text-xl font-semibold tracking-tight text-foreground tabular-nums">
                {money(invoice.total, invoice.currency)}
              </p>
            </div>
          </div>

          {(pending || canEdit) && (
            <div className="border-t border-border/70 pt-3.5">
              <DecisionBar
                invoiceId={invoice.id}
                total={invoice.total}
                currency={invoice.currency}
                pending={pending}
                actions={invoice.actions ?? []}
                onFix={() => setTab("fields")}
              />
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="flex flex-col overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <div className="flex items-center justify-between border-b bg-slate-50/80 px-4 py-2.5 text-xs font-medium text-muted-foreground">
            <span className="flex items-center gap-1.5">
              <FileText className="size-3.5" aria-hidden="true" /> Source document
            </span>
            <span className="font-mono text-[11px]">{invoice.invoice_number ?? "PDF"}</span>
          </div>
          <iframe
            title="Invoice file"
            src={`/api/proxy/invoices/${invoice.id}/file`}
            className="h-[74vh] w-full bg-white"
          />
        </div>

        <Card className="min-w-0">
          <CardContent className="pt-0">
            <Tabs value={tab} onValueChange={(value) => setTab(String(value))}>
              <TabsList className="mb-2 w-full flex-wrap justify-start">
                <TabsTrigger value="fields">Fields</TabsTrigger>
                <TabsTrigger value="matching">Matching</TabsTrigger>
                <TabsTrigger value="ai">AI explanation</TabsTrigger>
                <TabsTrigger value="emails">Emails ({invoice.emails?.length ?? 0})</TabsTrigger>
                <TabsTrigger value="audit">Audit trail</TabsTrigger>
              </TabsList>
              <TabsContent value="fields">
                <FieldsTab invoice={invoice} editable={canEdit} />
              </TabsContent>
              <TabsContent value="matching">
                <MatchingTab invoice={invoice} />
              </TabsContent>
              <TabsContent value="ai">
                <ExplanationTab invoice={invoice} />
              </TabsContent>
              <TabsContent value="emails">
                <EmailsTab invoice={invoice} />
              </TabsContent>
              <TabsContent value="audit">
                <AuditTab invoice={invoice} />
              </TabsContent>
            </Tabs>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
