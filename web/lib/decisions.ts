"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";

import { api, must } from "./api";
import type { components } from "./api-types";

export type Decision = components["schemas"]["DecisionIn"];

const LABELS: Record<Decision["action"], string> = {
  accept: "Exception accepted",
  dispute: "Dispute started: the AI is drafting an email",
  reject: "Rejected",
  approve: "Approval recorded",
  send: "Email sent",
  discard: "Draft discarded",
};

/** Refresh everything that shows invoices after a person changed one. */
export function useRefreshInvoices() {
  const client = useQueryClient();
  return (invoiceId?: string) => {
    for (const key of ["invoices", "exceptions", "approvals", "emails"]) {
      void client.invalidateQueries({ queryKey: [key] });
    }
    if (invoiceId) void client.invalidateQueries({ queryKey: ["invoice", invoiceId] });
  };
}

/** POST /invoices/{id}/decision. The graph continues in the background (202). */
export function useDecision(invoiceId: string, onDone?: () => void) {
  const refresh = useRefreshInvoices();
  return useMutation({
    mutationFn: async (decision: Decision) =>
      must(
        await api.POST("/invoices/{invoice_id}/decision", {
          params: { path: { invoice_id: invoiceId } },
          body: decision,
        }),
      ),
    onSuccess: (_, decision) => {
      toast.success(LABELS[decision.action]);
      refresh(invoiceId);
      // The graph needs a moment; look again shortly.
      setTimeout(() => refresh(invoiceId), 2500);
      onDone?.();
    },
  });
}
