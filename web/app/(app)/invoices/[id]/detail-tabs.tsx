"use client";

import Link from "next/link";
import { useState } from "react";

import { useUser } from "@/components/user-context";
import { Button } from "@/components/ui/button";
import type { InvoiceDetail } from "@/lib/api";
import { moment, words } from "@/lib/format";

type Cited = { value: string; source: string };

function Sources({ cited }: { cited: Cited[] }) {
  const [open, setOpen] = useState(false);
  if (cited.length === 0) return null;
  const bySource = new Map<string, string[]>();
  for (const { value, source } of cited) bySource.set(source, [...(bySource.get(source) ?? []), value]);
  return (
    <div className="mt-2">
      <Button variant="link" size="sm" className="h-auto p-0" onClick={() => setOpen(!open)}>
        {open ? "Hide sources" : "Show sources"}
      </Button>
      {open && (
        <ul className="mt-1 flex flex-col gap-1 text-xs text-muted-foreground">
          {[...bySource].map(([source, values]) => (
            <li key={source}>
              <span className="font-medium text-foreground">
                {source === "facts" ? "Checks computed by code" : words(source.replace(/^get_/, ""))}
              </span>
              : {values.join(", ")}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

/** What the Exception Analyst said, per reason code, with the numbers it was given. */
export function ExplanationTab({ invoice }: { invoice: InvoiceDetail }) {
  const open = (invoice.exceptions ?? []).filter((item) => !item.resolved_at);
  const closed = (invoice.exceptions ?? []).filter((item) => item.resolved_at);
  if (open.length + closed.length === 0) {
    return <p className="pt-2 text-sm text-muted-foreground">No exceptions on this invoice.</p>;
  }
  return (
    <div className="flex flex-col gap-3 pt-2">
      {[...open, ...closed].map((item) => (
        <div key={item.id} className={`rounded-lg border p-3 ${item.resolved_at ? "opacity-60" : ""}`}>
          <div className="mb-1 flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-medium text-amber-900">
              {words(item.reason_code)}
            </span>
            {item.ai_summary && (
              <span className="rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-violet-900">
                AI
              </span>
            )}
            {item.resolved_at && <span className="text-xs text-muted-foreground">Resolved: {item.resolution}</span>}
          </div>
          <p className="text-sm">
            {item.ai_summary ?? "No AI explanation: a person should look at the matching details."}
          </p>
          {item.suggested_action && (
            <p className="mt-1 text-xs text-muted-foreground">Suggested: {words(item.suggested_action)}</p>
          )}
          <Sources cited={(item.cited_numbers ?? []) as Cited[]} />
        </div>
      ))}
    </div>
  );
}

export function EmailsTab({ invoice }: { invoice: InvoiceDetail }) {
  const emails = invoice.emails ?? [];
  if (emails.length === 0) return <p className="pt-2 text-sm text-muted-foreground">No emails yet.</p>;
  return (
    <ul className="flex flex-col gap-3 pt-2">
      {emails.map((email) => (
        <li key={email.id} className="rounded-lg border p-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="font-medium">{email.subject}</p>
            <span className="text-xs text-muted-foreground">
              {words(email.status)} {email.sent_at ? `· sent ${moment(email.sent_at)}` : ""}
            </span>
          </div>
          <p className="text-xs text-muted-foreground">To {email.to_email}</p>
          <p className="mt-2 text-sm whitespace-pre-wrap">{email.body}</p>
          {email.status === "draft" && (
            <Link href={`/emails?id=${email.id}`} className="mt-2 inline-block text-sm font-medium underline">
              Open in the email editor
            </Link>
          )}
        </li>
      ))}
    </ul>
  );
}

export function AuditTab({ invoice }: { invoice: InvoiceDetail }) {
  const user = useUser();
  const rows = invoice.audit ?? [];
  const who = (type: string, id: string | null) =>
    type === "user" ? (id === user.id ? "You" : `User ${id?.slice(0, 8) ?? ""}`) : words(id ?? type);
  return (
    <ol className="relative flex flex-col gap-3 border-l pt-2 pl-4">
      {rows.map((row, index) => (
        <li key={index} className="text-sm">
          <span className="absolute -left-1.5 mt-1.5 size-3 rounded-full border bg-background" aria-hidden />
          <p className="font-medium">{words(row.action.replace(".", " "))}</p>
          <p className="text-xs text-muted-foreground">
            {who(row.actor_type, row.actor_id)} · {moment(row.created_at)}
          </p>
          {row.after && "status" in row.after && (
            <p className="text-xs">Status: {words(String(row.after.status))}</p>
          )}
        </li>
      ))}
    </ol>
  );
}
