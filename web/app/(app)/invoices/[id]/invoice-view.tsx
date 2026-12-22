"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { DecisionBar } from "@/components/decision-bar";
import { optionFor } from "@/components/guarded-button";
import { StatusBadge } from "@/components/status-badge";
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

  if (isPending) return <Skeleton className="h-96 w-full" />;
  if (!invoice) return <p>Invoice not found.</p>;
  const pending = invoice.pending_action as { type?: string; draft_id?: string; message?: string } | null;
  const canEdit = optionFor(invoice.actions, "edit_fields")?.allowed ?? false;

  return (
    <div className="flex flex-col gap-4">
      <Link href="/invoices" className="flex items-center gap-1 text-sm text-muted-foreground hover:underline">
        <ArrowLeft className="size-4" aria-hidden /> Invoices
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold tracking-tight">
            {invoice.vendor_name ?? "Unknown vendor"}
            {invoice.is_urgent && <AlertTriangle className="size-5 text-amber-600" aria-label="Urgent" />}
          </h1>
          <p className="text-sm text-muted-foreground">
            {invoice.invoice_number ?? "No number"} · {day(invoice.invoice_date)} · due {day(invoice.due_date)} ·{" "}
            <span className="font-medium text-foreground tabular-nums">{money(invoice.total, invoice.currency)}</span>
          </p>
        </div>
        <StatusBadge status={invoice.status} />
      </div>
      <DecisionBar
        invoiceId={invoice.id}
        total={invoice.total}
        currency={invoice.currency}
        pending={pending}
        actions={invoice.actions ?? []}
        onFix={() => setTab("fields")}
      />
      <div className="grid gap-4 lg:grid-cols-2">
        <iframe
          title="Invoice file"
          src={`/api/proxy/invoices/${invoice.id}/file`}
          className="h-[75vh] w-full rounded-lg border bg-white"
        />
        <Tabs value={tab} onValueChange={(value) => setTab(String(value))}>
          <TabsList className="flex-wrap">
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
      </div>
    </div>
  );
}
