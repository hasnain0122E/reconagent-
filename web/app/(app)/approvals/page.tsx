"use client";

import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "sonner";

import { DecisionDialog } from "@/components/decision-dialog";
import { GuardedButton } from "@/components/guarded-button";
import { EmptyState, PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useUser } from "@/components/user-context";
import { api, must, type Schemas, toApiError } from "@/lib/api";
import { useDecision } from "@/lib/decisions";
import { day, money } from "@/lib/format";
import { canExportPayments } from "@/lib/roles";

type Item = Schemas["ApprovalQueueItem"];

function Row({ item }: { item: Item }) {
  const [dialog, setDialog] = useState<"approve" | "reject" | null>(null);
  const decision = useDecision(item.invoice.id, () => setDialog(null));
  const { invoice } = item;
  const amount = money(invoice.total, invoice.currency);
  const option = { action: "approve", allowed: item.allowed, reason: item.reason };
  return (
    <TableRow>
      <TableCell className="font-medium">
        <Link href={`/invoices/${invoice.id}`} className="hover:underline">
          {invoice.vendor_name ?? "Unknown vendor"}
        </Link>
        <p className="text-xs text-muted-foreground">{invoice.invoice_number}</p>
      </TableCell>
      <TableCell>{day(invoice.due_date)}</TableCell>
      <TableCell className="text-right tabular-nums">{amount}</TableCell>
      <TableCell>{item.approvals > 0 ? `${item.approvals} of 2` : "—"}</TableCell>
      <TableCell className="text-right">
        <div className="flex justify-end gap-2">
          <GuardedButton option={option} size="sm" disabled={decision.isPending} onClick={() => setDialog("approve")}>
            Approve {amount}
          </GuardedButton>
          <GuardedButton
            option={{ action: "reject", allowed: true, reason: null }}
            size="sm"
            variant="outline"
            disabled={decision.isPending}
            onClick={() => setDialog("reject")}
          >
            Reject
          </GuardedButton>
        </div>
        <DecisionDialog
          open={dialog === "approve"}
          onOpenChange={(open) => !open && setDialog(null)}
          title={`Approve ${amount} for payment`}
          description={`${invoice.vendor_name ?? "Unknown vendor"}, invoice ${invoice.invoice_number ?? ""}`}
          confirmLabel={`Approve ${amount}`}
          pending={decision.isPending}
          onConfirm={(comment) => decision.mutate({ action: "approve", comment: comment || null })}
        />
        <DecisionDialog
          open={dialog === "reject"}
          onOpenChange={(open) => !open && setDialog(null)}
          title="Reject the payment"
          description="The invoice will not be paid."
          confirmLabel="Reject"
          destructive
          pending={decision.isPending}
          onConfirm={(comment) => decision.mutate({ action: "reject", comment: comment || null })}
        />
      </TableCell>
    </TableRow>
  );
}

async function downloadPayments() {
  const response = await fetch("/api/proxy/payments/export");
  if (!response.ok) {
    toast.error((await toApiError(response)).message);
    return;
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `payments-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}

export default function ApprovalsPage() {
  const user = useUser();
  const [showAll, setShowAll] = useState(false);
  const { data, isPending } = useQuery({
    queryKey: ["approvals"],
    queryFn: async () => must(await api.GET("/approvals")),
    refetchInterval: 10_000,
  });
  const mine = data?.filter((item) => item.allowed) ?? [];
  const others = data?.filter((item) => !item.allowed) ?? [];
  const shown = showAll ? [...mine, ...others] : mine;

  return (
    <>
      <PageHeader
        title="Approvals"
        description={
          user.role === "manager"
            ? "Invoices waiting for payment approval."
            : `Invoices you may approve, up to ${money(user.approval_limit ?? "5000", "USD")}.`
        }
      >
        {canExportPayments(user.role) && (
          <Button variant="outline" onClick={downloadPayments}>
            <Download aria-hidden /> Payment CSV
          </Button>
        )}
      </PageHeader>
      {isPending ? (
        <Skeleton className="h-48 w-full" />
      ) : shown.length === 0 ? (
        <EmptyState title="Nothing waiting for you">
          {others.length > 0 && `${others.length} invoices wait for someone else.`}
        </EmptyState>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Vendor</TableHead>
                <TableHead>Due</TableHead>
                <TableHead className="text-right">Amount</TableHead>
                <TableHead>Approvals</TableHead>
                <TableHead className="text-right">Decision</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((item) => (
                <Row key={item.invoice.id} item={item} />
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      {others.length > 0 && (
        <Button variant="link" className="mt-2 px-0" onClick={() => setShowAll(!showAll)}>
          {showAll ? "Hide" : "Show"} {others.length} invoices waiting for someone else
        </Button>
      )}
    </>
  );
}
