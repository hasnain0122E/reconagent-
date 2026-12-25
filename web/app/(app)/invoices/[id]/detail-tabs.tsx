"use client";

import { ChevronDown, ChevronRight, Mail } from "lucide-react";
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
    <div className="mt-2.5 border-t border-border/60 pt-2">
      <Button
        variant="link"
        size="sm"
        className="h-auto gap-1 p-0 text-xs text-muted-foreground hover:text-foreground"
        onClick={() => setOpen(!open)}
      >
        {open ? (
          <ChevronDown className="size-3.5" aria-hidden="true" />
        ) : (
          <ChevronRight className="size-3.5" aria-hidden="true" />
        )}
        {open ? "Hide sources" : "Show sources"}
      </Button>
      {open && (
        <ul className="mt-2 flex flex-col gap-1 rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
          {[...bySource].map(([source, values]) => (
            <li key={source}>
              <span className="font-medium text-foreground">
                {source === "facts" ? "Checks computed by code" : words(source.replace(/^get_/, ""))}
              </span>
              : <span className="font-mono">{values.join(", ")}</span>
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
    return <p className="pt-3 text-sm text-muted-foreground">No exceptions on this invoice.</p>;
  }
  return (
    <div className="flex flex-col gap-3 pt-2">
      {[...open, ...closed].map((item) => (
        <div
          key={item.id}
          className={`rounded-xl border border-l-[3px] p-4 ${
            item.resolved_at
              ? "border-border border-l-slate-300 bg-muted/30 opacity-70"
              : "border-border border-l-indigo-500 bg-indigo-50/25"
          }`}
        >
          <div className="mb-2 flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
              {words(item.reason_code)}
            </span>
            {item.ai_summary && (
              <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-indigo-800 ring-1 ring-inset ring-indigo-200">
                AI
              </span>
            )}
            {item.resolved_at && (
              <span className="text-xs text-muted-foreground">Resolved: {item.resolution}</span>
            )}
          </div>
          <p className="text-sm leading-relaxed text-foreground">
            {item.ai_summary ?? "No AI explanation: a person should look at the matching details."}
          </p>
          {item.suggested_action && (
            <p className="mt-2 text-xs text-muted-foreground">
              Suggested action:{" "}
              <span className="font-medium text-foreground">{words(item.suggested_action)}</span>
            </p>
          )}
          <Sources cited={(item.cited_numbers ?? []) as Cited[]} />
        </div>
      ))}
    </div>
  );
}

export function EmailsTab({ invoice }: { invoice: InvoiceDetail }) {
  const emails = invoice.emails ?? [];
  if (emails.length === 0) return <p className="pt-3 text-sm text-muted-foreground">No emails yet.</p>;
  return (
    <ul className="flex flex-col gap-3 pt-2">
      {emails.map((email) => (
        <li key={email.id} className="rounded-xl border bg-background/50 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-2 font-medium text-foreground">
              <Mail className="size-3.5 text-muted-foreground" aria-hidden="true" />
              {email.subject}
            </p>
            <span className="rounded-full bg-muted px-2 py-0.5 text-xs font-medium text-muted-foreground">
              {words(email.status)} {email.sent_at ? `· sent ${moment(email.sent_at)}` : ""}
            </span>
          </div>
          <p className="mt-1 font-mono text-xs text-muted-foreground">To {email.to_email}</p>
          <p className="mt-3 rounded-lg border bg-card p-3 text-sm leading-relaxed whitespace-pre-wrap">
            {email.body}
          </p>
          {email.status === "draft" && (
            <Link
              href={`/emails?id=${email.id}`}
              className="mt-2.5 inline-block text-xs font-medium text-primary hover:underline"
            >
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
    <ol className="relative ml-2 flex flex-col gap-4 border-l border-border pt-2 pl-5">
      {rows.map((row, index) => (
        <li key={index} className="relative text-sm">
          <span
            className={`absolute top-1.5 -left-[25px] size-2.5 rounded-full ring-4 ring-card ${
              row.actor_type === "user"
                ? "bg-primary"
                : row.actor_type === "agent"
                  ? "bg-indigo-500"
                  : "bg-slate-400"
            }`}
            aria-hidden="true"
          />
          <p className="font-medium text-foreground">{words(row.action.replace(".", " "))}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {who(row.actor_type, row.actor_id)} · {moment(row.created_at)}
          </p>
          {row.after && "status" in row.after && (
            <p className="mt-1 inline-block rounded bg-muted px-2 py-0.5 text-xs font-medium text-foreground/80">
              Status: {words(String(row.after.status))}
            </p>
          )}
        </li>
      ))}
    </ol>
  );
}
