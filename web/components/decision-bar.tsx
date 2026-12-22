"use client";

import Link from "next/link";
import { useState } from "react";

import { DecisionDialog } from "@/components/decision-dialog";
import { GuardedButton, optionFor } from "@/components/guarded-button";
import { Button } from "@/components/ui/button";
import type { ActionOption } from "@/lib/api";
import { useDecision } from "@/lib/decisions";
import { money } from "@/lib/format";

type Pending = { type?: string; draft_id?: string | null; message?: string } | null;
type Dialog = "accept" | "reject" | "approve" | null;

type Props = {
  invoiceId: string;
  total: string | null;
  currency: string | null;
  pending: Pending;
  actions: ActionOption[];
  onFix?: () => void;
};

/** The buttons for what the invoice waits for. Each is enabled only if the API allows it. */
export function DecisionBar({ invoiceId, total, currency, pending, actions, onFix }: Props) {
  const [dialog, setDialog] = useState<Dialog>(null);
  const decision = useDecision(invoiceId, () => setDialog(null));
  const option = (action: string) => optionFor(actions, action);
  const busy = decision.isPending;
  const type = pending?.type;

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="decision-bar">
      {(type === "exception_decision" || !type) && onFix && (
        <GuardedButton option={option("edit_fields")} variant="outline" onClick={onFix}>
          Fix fields
        </GuardedButton>
      )}
      {type === "exception_decision" && (
        <>
          <GuardedButton option={option("accept")} variant="outline" disabled={busy} onClick={() => setDialog("accept")}>
            Accept
          </GuardedButton>
          <GuardedButton
            option={option("dispute")}
            disabled={busy}
            onClick={() => decision.mutate({ action: "dispute" })}
          >
            Dispute with vendor
          </GuardedButton>
          <GuardedButton option={option("reject")} variant="destructive" disabled={busy} onClick={() => setDialog("reject")}>
            Reject
          </GuardedButton>
        </>
      )}
      {type === "payment_approval" && (
        <>
          <GuardedButton option={option("approve")} disabled={busy} onClick={() => setDialog("approve")}>
            Approve {money(total, currency)}
          </GuardedButton>
          <GuardedButton option={option("reject")} variant="destructive" disabled={busy} onClick={() => setDialog("reject")}>
            Reject payment
          </GuardedButton>
        </>
      )}
      {type === "email_approval" && (
        <>
          <Button nativeButton={false} render={<Link href={`/emails?id=${pending?.draft_id ?? ""}`} />}>
            Review dispute email
          </Button>
          <GuardedButton
            option={option("discard")}
            variant="outline"
            disabled={busy}
            onClick={() => decision.mutate({ action: "discard" })}
          >
            Discard draft
          </GuardedButton>
        </>
      )}
      {pending?.message && <p className="w-full text-sm text-amber-700">{pending.message}</p>}

      <DecisionDialog
        open={dialog === "accept"}
        onOpenChange={(open) => !open && setDialog(null)}
        title="Accept the exception"
        description="The invoice goes on to payment approval as it is. Say why it is right."
        confirmLabel="Accept"
        requireText
        textLabel="Reason"
        pending={busy}
        onConfirm={(reason) => decision.mutate({ action: "accept", reason })}
      />
      <DecisionDialog
        open={dialog === "reject"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={type === "payment_approval" ? "Reject the payment" : "Reject the invoice"}
        description="The invoice will not be paid."
        confirmLabel="Reject"
        destructive
        textLabel={type === "payment_approval" ? "Comment" : "Reason"}
        pending={busy}
        onConfirm={(text) =>
          decision.mutate(
            type === "payment_approval"
              ? { action: "reject", comment: text || null }
              : { action: "reject", reason: text || null },
          )
        }
      />
      <DecisionDialog
        open={dialog === "approve"}
        onOpenChange={(open) => !open && setDialog(null)}
        title={`Approve ${money(total, currency)} for payment`}
        description="Your approval is recorded with your name. Invoices over $20,000 need a second approval."
        confirmLabel={`Approve ${money(total, currency)}`}
        pending={busy}
        onConfirm={(comment) => decision.mutate({ action: "approve", comment: comment || null })}
      />
    </div>
  );
}
