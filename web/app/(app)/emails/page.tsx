"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { toast } from "sonner";

import { GuardedButton, optionFor } from "@/components/guarded-button";
import { EmptyState, PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, must, type Schemas } from "@/lib/api";
import { useDecision, useRefreshInvoices } from "@/lib/decisions";
import { moment, words } from "@/lib/format";

type Email = Schemas["EmailOut"];

function Editor({ email }: { email: Email }) {
  const [subject, setSubject] = useState(email.subject);
  const [body, setBody] = useState(email.body);
  const refresh = useRefreshInvoices();
  const { data: invoice } = useQuery({
    queryKey: ["invoice", email.invoice_id],
    queryFn: async () =>
      must(await api.GET("/invoices/{invoice_id}", { params: { path: { invoice_id: email.invoice_id } } })),
    refetchInterval: (query) => (query.state.data?.processing ? 2500 : false),
  });
  const pending = invoice?.pending_action as { type?: string; draft_id?: string } | null | undefined;
  const waitingHere = pending?.type === "email_approval" && pending.draft_id === email.id;
  const editable = email.status === "draft" || email.status === "blocked";
  const changed = subject !== email.subject || body !== email.body;

  const save = useMutation({
    mutationFn: async () =>
      must(await api.PUT("/emails/{email_id}", { params: { path: { email_id: email.id } }, body: { subject, body } })),
    onSuccess: () => {
      toast.success("Draft saved");
      refresh(email.invoice_id);
    },
  });
  const send = useMutation({
    mutationFn: async () =>
      must(await api.POST("/emails/{email_id}/approve-send", { params: { path: { email_id: email.id } } })),
    onSuccess: () => {
      toast.success("Approved: the email is being sent");
      refresh(email.invoice_id);
      setTimeout(() => refresh(email.invoice_id), 2500);
    },
  });
  const discard = useDecision(email.invoice_id);

  const sendOption = optionFor(invoice?.actions, "send");
  const sendState =
    sendOption && !waitingHere ? { ...sendOption, allowed: false, reason: "This draft is not waiting to be sent" } : sendOption;
  const blockedBySave = changed ? { action: "send", allowed: false, reason: "Save your changes first" } : sendState;

  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-muted-foreground">
        To <span className="font-medium text-foreground">{email.to_email}</span> ·{" "}
        <Link href={`/invoices/${email.invoice_id}`} className="underline">
          Open invoice
        </Link>{" "}
        · {words(email.status)}
        {email.sent_at && ` ${moment(email.sent_at)}`}
      </p>
      {email.status === "blocked" && (
        <p className="text-sm text-amber-700">
          This draft broke the email rules (no bank details, promises or threats). Rewrite it, then save.
        </p>
      )}
      <div className="flex flex-col gap-1">
        <Label htmlFor="subject">Subject</Label>
        <Input id="subject" value={subject} disabled={!editable} maxLength={200} onChange={(e) => setSubject(e.target.value)} />
      </div>
      <div className="flex flex-col gap-1">
        <Label htmlFor="body">Body</Label>
        <Textarea id="body" value={body} disabled={!editable} rows={14} maxLength={4000} onChange={(e) => setBody(e.target.value)} />
      </div>
      {editable && (
        <div className="flex flex-wrap justify-end gap-2">
          {waitingHere && (
            <GuardedButton
              option={optionFor(invoice?.actions, "discard")}
              variant="outline"
              disabled={discard.isPending}
              onClick={() => discard.mutate({ action: "discard" })}
            >
              Discard
            </GuardedButton>
          )}
          <Button variant="outline" disabled={!changed || save.isPending} onClick={() => save.mutate()}>
            Save draft
          </Button>
          <GuardedButton option={blockedBySave} disabled={send.isPending || email.status !== "draft"} onClick={() => send.mutate()}>
            Approve and send
          </GuardedButton>
        </div>
      )}
    </div>
  );
}

function EmailsView() {
  const router = useRouter();
  const selected = useSearchParams().get("id");
  const { data, isPending } = useQuery({
    queryKey: ["emails"],
    queryFn: async () => must(await api.GET("/emails")),
  });
  const current = data?.find((email) => email.id === selected) ?? data?.find((email) => email.status === "draft");

  return (
    <>
      <PageHeader title="Dispute emails" description="Drafts written by the AI. A person approves every email." />
      {isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : !data || data.length === 0 ? (
        <EmptyState title="No emails yet">Disputing an exception creates a draft here.</EmptyState>
      ) : (
        <div className="grid gap-4 lg:grid-cols-[18rem_1fr]">
          <ul className="flex flex-col gap-1">
            {data.map((email) => (
              <li key={email.id}>
                <button
                  type="button"
                  onClick={() => router.replace(`/emails?id=${email.id}`)}
                  className={`w-full rounded-md p-2 text-left text-sm ${email.id === current?.id ? "bg-muted" : "hover:bg-muted/50"}`}
                >
                  <p className="truncate font-medium">{email.subject}</p>
                  <p className="text-xs text-muted-foreground">
                    {words(email.status)} · {moment(email.created_at)}
                  </p>
                </button>
              </li>
            ))}
          </ul>
          {current ? <Editor key={`${current.id}-${current.status}`} email={current} /> : <p>Select an email.</p>}
        </div>
      )}
    </>
  );
}

export default function EmailsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-64 w-full" />}>
      <EmailsView />
    </Suspense>
  );
}
