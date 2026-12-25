"use client";

import { ArrowUpRight, Loader2, MessageSquareText, Send, ShieldCheck } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { type Schemas, toApiError } from "@/lib/api";
import { words } from "@/lib/format";

type ChatEvent = Schemas["ChatEvent"];
type Answer = Schemas["AnswerEvent"];
type ToolCall = Schemas["ToolEvent"];

type Turn = {
  id: number;
  question: string;
  tools: ToolCall[];
  answer?: Answer;
  error?: string;
};

const EXAMPLES = [
  "Which vendor had the most price exceptions last month?",
  "How are unpaid invoices spread across the aging buckets?",
  "Which vendors had disputed invoices in the last 3 months?",
  "What did the AI cost this month, by agent?",
];

const TOOL_NAMES: Record<string, string> = {
  query_invoices: "Invoices",
  query_exceptions: "Exceptions",
  aging_report: "Aging report",
  vendor_stats: "Vendor statistics",
  cost_report: "AI cost report",
};

function argsText(args: Record<string, unknown>): string {
  const parts = Object.entries(args).map(([key, value]) => `${words(key)}: ${String(value)}`);
  return parts.length ? parts.join(", ") : "no filters";
}

/** POST /chat and hand each server-sent event to `onEvent` as it arrives. */
async function streamChat(message: string, onEvent: (event: ChatEvent) => void): Promise<void> {
  const response = await fetch("/api/proxy/chat", {
    method: "POST",
    headers: { "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify({ message }),
  });
  if (response.status === 401) {
    // A full page load on purpose, as in lib/api.ts: it drops every cached query of the old session.
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign(`/login?next=${encodeURIComponent("/assistant")}`);
    return;
  }
  if (!response.ok || !response.body) throw await toApiError(response);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const blocks = buffer.split("\n\n");
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const line = block.split("\n").find((part) => part.startsWith("data: "));
      if (line) onEvent(JSON.parse(line.slice(6)) as ChatEvent);
    }
  }
}

function ResultTable({ rows }: { rows: Record<string, unknown>[] }) {
  const columns = Object.keys(rows[0] ?? {});
  return (
    <div className="mt-3.5 max-h-80 overflow-auto rounded-lg border bg-background">
      <Table>
        <TableHeader>
          <TableRow>
            {columns.map((column) => (
              <TableHead key={column}>{words(column)}</TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row, index) => (
            <TableRow key={index}>
              {columns.map((column) => (
                <TableCell key={column} className="font-mono text-xs tabular-nums">
                  {row[column] === null || row[column] === undefined ? "—" : String(row[column])}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}

function Sources({ answer }: { answer: Answer }) {
  const sources = answer.sources ?? [];
  if (sources.length === 0) return null;
  return (
    <details className="mt-3.5 border-t border-border/60 pt-2.5 text-xs" data-testid="sources">
      <summary className="cursor-pointer font-medium text-muted-foreground hover:text-foreground">
        Sources ({sources.length})
      </summary>
      <ul className="mt-2 flex flex-col gap-1.5 rounded-lg bg-muted/50 px-3 py-2">
        {sources.map((source, index) => (
          <li key={index} className="flex flex-wrap items-center gap-1.5">
            <span className="font-medium text-foreground">
              {TOOL_NAMES[source.tool] ?? source.tool}
            </span>
            <span className="text-muted-foreground">
              · {argsText(source.args ?? {})} ·{" "}
              <span className="font-mono">{source.rows ?? 0} rows</span>
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function AnswerView({ turn, busy }: { turn: Turn; busy: boolean }) {
  const { answer } = turn;
  if (turn.error) {
    return (
      <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700">
        {turn.error}
      </p>
    );
  }
  if (!answer) {
    const last = turn.tools.at(-1);
    return (
      <p
        className="flex items-center gap-2 text-sm text-muted-foreground"
        data-testid="chat-progress"
      >
        {busy && <Loader2 className="size-4 animate-spin text-primary" aria-hidden="true" />}
        {last
          ? `Reading ${TOOL_NAMES[last.tool] ?? last.tool} (${argsText(last.args ?? {})})`
          : "Thinking…"}
      </p>
    );
  }
  return (
    <div data-testid="chat-answer">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-indigo-800 ring-1 ring-inset ring-indigo-200">
          AI
        </span>
        {answer.refused && (
          <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 ring-1 ring-inset ring-slate-200">
            Not something I can do
          </span>
        )}
        {answer.grounded === false && !answer.refused && (
          <span className="rounded-full bg-amber-50 px-2 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
            Not verified
          </span>
        )}
      </div>
      <p className="text-sm leading-relaxed text-foreground">{answer.answer_text}</p>
      {answer.table && answer.table.length > 0 && <ResultTable rows={answer.table} />}
      <Sources answer={answer} />
    </div>
  );
}

export default function AssistantPage() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Braces on purpose: scrollIntoView may return a promise, which React would call as cleanup.
    void end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns]);

  async function ask(question: string) {
    const message = question.trim();
    if (!message || busy) return;
    const id = Date.now();
    const update = (change: (turn: Turn) => Turn) =>
      setTurns((all) => all.map((turn) => (turn.id === id ? change(turn) : turn)));
    setTurns((all) => [...all, { id, question: message, tools: [] }]);
    setText("");
    setBusy(true);
    try {
      await streamChat(message, (event) => {
        if (event.type === "tool") update((turn) => ({ ...turn, tools: [...turn.tools, event] }));
        else if (event.type === "answer") update((turn) => ({ ...turn, answer: event }));
        else if (event.type === "error") update((turn) => ({ ...turn, error: event.message }));
      });
    } catch (error) {
      update((turn) => ({
        ...turn,
        error: error instanceof Error ? error.message : "Request failed",
      }));
    } finally {
      update((turn) =>
        turn.answer || turn.error ? turn : { ...turn, error: "No answer arrived" },
      );
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Assistant"
        description="Ask plain-English questions about invoices, exceptions, vendors, aging, and AI cost."
      >
        <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-200">
          <ShieldCheck className="size-3.5" aria-hidden="true" />
          Read-only reports · Verified numbers
        </span>
      </PageHeader>
      <div className="mx-auto flex max-w-3xl flex-col gap-5">
        {turns.length === 0 && (
          <div className="rounded-2xl border bg-card p-6 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
            <div className="mb-4 flex items-center gap-2.5">
              <div
                className="flex size-9 items-center justify-center rounded-lg bg-blue-50 text-blue-700 ring-1 ring-inset ring-blue-200/80"
                aria-hidden="true"
              >
                <MessageSquareText className="size-4" />
              </div>
              <div>
                <p className="text-sm font-semibold text-foreground">Insights analyst</p>
                <p className="text-xs text-muted-foreground">
                  Every figure is queried through fixed read-only tools and cited below the answer.
                </p>
              </div>
            </div>
            <div className="grid gap-2.5 sm:grid-cols-2" data-testid="examples">
              {EXAMPLES.map((example) => (
                <button
                  key={example}
                  type="button"
                  onClick={() => ask(example)}
                  className="group flex items-start justify-between gap-2 rounded-xl border border-border/80 bg-background/60 p-3.5 text-left text-sm text-foreground transition-colors hover:border-primary/40 hover:bg-accent/50"
                >
                  <span className="leading-snug">{example}</span>
                  <ArrowUpRight
                    className="mt-0.5 size-4 shrink-0 text-muted-foreground transition-colors group-hover:text-primary"
                    aria-hidden="true"
                  />
                </button>
              ))}
            </div>
          </div>
        )}

        {turns.map((turn) => (
          <div key={turn.id} className="flex flex-col gap-2.5">
            <div className="max-w-[85%] self-end rounded-2xl rounded-br-sm bg-primary px-4 py-2.5 text-sm text-primary-foreground shadow-xs">
              {turn.question}
            </div>
            <div className="rounded-2xl rounded-bl-sm border bg-card px-5 py-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
              <AnswerView turn={turn} busy={busy} />
            </div>
          </div>
        ))}
        <div ref={end} />

        <form
          className="sticky bottom-4 flex items-end gap-2 rounded-xl border border-border bg-card p-2.5 shadow-[0_6px_24px_rgba(15,23,42,0.08)]"
          onSubmit={(event) => {
            event.preventDefault();
            void ask(text);
          }}
        >
          <Textarea
            value={text}
            onChange={(event) => setText(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey) {
                event.preventDefault();
                void ask(text);
              }
            }}
            placeholder="Ask about vendors, exceptions, aging, or AI spend…"
            aria-label="Question"
            maxLength={1000}
            rows={1}
            className="min-h-10 resize-none border-0 bg-transparent shadow-none focus-visible:ring-0"
          />
          <Button type="submit" size="icon" disabled={busy || !text.trim()} aria-label="Send">
            {busy ? <Loader2 className="animate-spin" /> : <Send />}
          </Button>
        </form>
      </div>
    </>
  );
}
