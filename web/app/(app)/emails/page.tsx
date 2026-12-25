"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertCircle, Mail } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { toast } from "sonner";

import { GuardedButton, optionFor } from "@/components/guarded-button";
import { EmptyState, PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { api, must, type Schemas } from "@/lib/api";
import { useDecision, useRefreshInvoices } from "@/lib/decisions";
import { moment, words } from "@/lib/format";

type Email = Schemas["EmailOut"];

const STATUS_STYLE: Record<string, string> = {
  draft: "bg-blue-50 text-blue-700 ring-blue-200",
  approved: "bg-blue-50 text-blue-700 ring-blue-200",
  sent: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  blocked: "bg-amber-50 text-amber-800 ring-amber-200",
  discarded: "bg-slate-100 text-slate-600 ring-slate-200",
};

function EmailStatusPill({ status }: { status: string }) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${
        STATUS_STYLE[status] ?? "bg-slate-100 text-slate-700 ring-slate-200"
      }`}
    >
      {words(status)}
    </span>
  );
}

function Editor({ email }: { email: Email }) {
  const [subject, setSubject] = useState(email.subject);
  const [body, setBody] = useState(email.body);
  const refresh = useRefreshInvoices();
  const { data: invoice } = useQuery({
    queryKey: ["invoice", email.invoice_id],
    queryFn: async () =>
      must(
        await api.GET("/invoices/{invoice_id}", { params: { path: { invoice_id: email.invoice_id } } }),
      ),
    refetchInterval: (query) => (query.state.data?.processing ? 2500 : false),
  });
  const pending = invoice?.pending_action as { type?: string; draft_id?: string } | null | undefined;
  const waitingHere = pending?.type === "email_approval" && pending.draft_id === email.id;
  const editable = email.status === "draft" || email.status === "blocked";
  const changed = subject !== email.subject || body !== email.body;

  const save = useMutation({
    mutationFn: async () =>
      must(
        await api.PUT("/emails/{email_id}", {
          params: { path: { email_id: email.id } },
          body: { subject, body },
        }),
      ),
    onSuccess: () => {
      toast.success("Draft saved");
      refresh(email.invoice_id);
    },
  });
  const send = useMutation({
    mutationFn: async () =>
      must(
        await api.POST("/emails/{email_id}/approve-send", {
          params: { path: { email_id: email.id } },
        }),
      ),
    onSuccess: () => {
      toast.success("Approved: the email is being sent");
      refresh(email.invoice_id);
      setTimeout(() => refresh(email.invoice_id), 2500);
    },
  });
  const discard = useDecision(email.invoice_id);

  const sendOption = optionFor(invoice?.actions, "send");
  const sendState =
    sendOption && !waitingHere
      ? { ...sendOption, allowed: false, reason: "This draft is not waiting to be sent" }
      : sendOption;
  const blockedBySave = changed
    ? { action: "send", allowed: false, reason: "Save your changes first" }
    : sendState;

  return (
    <Card>
      <CardContent className="flex flex-col gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/70 pb-3.5">
          <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
            <span>To</span>
            <span className="rounded-md bg-muted px-2 py-0.5 font-mono text-xs font-medium text-foreground">
              {email.to_email}
            </span>
            <EmailStatusPill status={email.status} />
            {email.sent_at && (
              <span className="text-xs text-muted-foreground">Sent {moment(email.sent_at)}</span>
            )}
          </div>
          <Link
            href={`/invoices/${email.invoice_id}`}
            className="text-xs font-medium text-primary hover:underline"
          >
            Open invoice
          </Link>
        </div>

        {email.status === "blocked" && (
          <div className="flex items-start gap-2.5 rounded-lg border border-amber-200 bg-amber-50 px-3.5 py-2.5 text-sm text-amber-900">
            <AlertCircle className="mt-0.5 size-4 shrink-0 text-amber-700" aria-hidden="true" />
            <p>
              This draft broke the email rules (no bank details, promises or threats). Rewrite it,
              then save.
            </p>
          </div>
        )}

        <div className="flex flex-col gap-1.5">
          <Label htmlFor="subject" className="text-xs text-muted-foreground">
            Subject
          </Label>
          <Input
            id="subject"
            value={subject}
            disabled={!editable}
            maxLength={200}
            onChange={(e) => setSubject(e.target.value)}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="body" className="text-xs text-muted-foreground">
            Body
          </Label>
          <Textarea
            id="body"
            value={body}
            disabled={!editable}
            rows={14}
            maxLength={4000}
            className="leading-relaxed"
            onChange={(e) => setBody(e.target.value)}
          />
        </div>

        {editable && (
          <div className="flex flex-wrap justify-end gap-2 border-t border-border/70 pt-3.5">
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
            <Button
              variant="outline"
              disabled={!changed || save.isPending}
              onClick={() => save.mutate()}
            >
              Save draft
            </Button>
            <GuardedButton
              option={blockedBySave}
              disabled={send.isPending || email.status !== "draft"}
              onClick={() => send.mutate()}
            >
              Approve and send
            </GuardedButton>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function EmailsView() {
  const router = useRouter();
  const selected = useSearchParams().get("id");
  const { data, isPending } = useQuery({
    queryKey: ["emails"],
    queryFn: async () => must(await api.GET("/emails")),
  });
  const current =
    data?.find((email) => email.id === selected) ?? data?.find((email) => email.status === "draft");

  return (
    <>
      <PageHeader
        title="Dispute emails"
        description="Drafts written by the AI using verified exception facts. A person approves every email before it sends."
      />
      {isPending ? (
        <Skeleton className="h-72 w-full rounded-xl" />
      ) : !data || data.length === 0 ? (
        <EmptyState title="No emails yet">Disputing an exception creates a draft here.</EmptyState>
      ) : (
        <div className="grid gap-5 lg:grid-cols-[20rem_1fr]">
          <Card size="sm" className="h-fit">
            <CardContent className="p-2">
              <ul className="flex flex-col gap-1">
                {data.map((email) => {
                  const active = email.id === current?.id;
                  return (
                    <li key={email.id}>
                      <button
                        type="button"
                        onClick={() => router.replace(`/emails?id=${email.id}`)}
                        className={`w-full rounded-lg px-3 py-2.5 text-left text-sm transition-colors ${
                          active
                            ? "bg-accent text-accent-foreground ring-1 ring-inset ring-primary/25"
                            : "hover:bg-muted/60"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <p className="line-clamp-1 font-medium text-foreground">{email.subject}</p>
                          <EmailStatusPill status={email.status} />
                        </div>
                        <p className="mt-1 flex items-center gap-1.5 text-xs text-muted-foreground">
                          <Mail className="size-3 shrink-0" aria-hidden="true" />
                          <span className="truncate">{moment(email.created_at)}</span>
                        </p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </CardContent>
          </Card>
          {current ? (
            <Editor key={`${current.id}-${current.status}`} email={current} />
          ) : (
            <EmptyState title="Select an email">Choose a draft from the list to inspect or edit it.</EmptyState>
          )}
        </div>
      )}
    </>
  );
}

export default function EmailsPage() {
  return (
    <Suspense fallback={<Skeleton className="h-72 w-full rounded-xl" />}>
      <EmailsView />
    </Suspense>
  );
}
