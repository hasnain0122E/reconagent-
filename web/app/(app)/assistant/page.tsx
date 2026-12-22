"use client";

import { Loader2, Send } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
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
    <div className="mt-3 max-h-80 overflow-auto rounded-md border">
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
                <TableCell key={column} className="tabular-nums">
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
    <details className="mt-3 text-xs" data-testid="sources">
      <summary className="cursor-pointer text-muted-foreground">Sources ({sources.length})</summary>
      <ul className="mt-2 flex flex-col gap-1">
        {sources.map((source, index) => (
          <li key={index}>
            <span className="font-medium">{TOOL_NAMES[source.tool] ?? source.tool}</span>
            <span className="text-muted-foreground">
              {" "}
              · {argsText(source.args ?? {})} · {source.rows ?? 0} rows
            </span>
          </li>
        ))}
      </ul>
    </details>
  );
}

function AnswerView({ turn, busy }: { turn: Turn; busy: boolean }) {
  const { answer } = turn;
  if (turn.error) return <p className="text-sm text-destructive">{turn.error}</p>;
  if (!answer) {
    const last = turn.tools.at(-1);
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground" data-testid="chat-progress">
        {busy && <Loader2 className="size-4 animate-spin" />}
        {last ? `Reading ${TOOL_NAMES[last.tool] ?? last.tool} (${argsText(last.args ?? {})})` : "Thinking"}
      </p>
    );
  }
  return (
    <div data-testid="chat-answer">
      {answer.refused && (
        <span className="mb-1 inline-block rounded bg-muted px-1.5 py-0.5 text-[10px] font-semibold">
          Not something I can do
        </span>
      )}
      {answer.grounded === false && !answer.refused && (
        <span className="mb-1 inline-block rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-900">
          Not verified
        </span>
      )}
      <p className="text-sm leading-relaxed">{answer.answer_text}</p>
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
      update((turn) => ({ ...turn, error: error instanceof Error ? error.message : "Request failed" }));
    } finally {
      update((turn) => (turn.answer || turn.error ? turn : { ...turn, error: "No answer arrived" }));
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Assistant"
        description="Ask about invoices, exceptions, vendors, aging and AI cost. It only reads reports."
      />
      <div className="mx-auto flex max-w-3xl flex-col gap-4">
        {turns.length === 0 && (
          <div className="flex flex-wrap gap-2" data-testid="examples">
            {EXAMPLES.map((example) => (
              <Button key={example} variant="outline" size="sm" onClick={() => ask(example)}>
                {example}
              </Button>
            ))}
          </div>
        )}
        {turns.map((turn) => (
          <div key={turn.id} className="flex flex-col gap-2">
            <div className="self-end rounded-lg bg-primary px-3 py-2 text-sm text-primary-foreground">
              {turn.question}
            </div>
            <div className="rounded-lg border bg-card px-4 py-3">
              <AnswerView turn={turn} busy={busy} />
            </div>
          </div>
        ))}
        <div ref={end} />
        <form
          className="sticky bottom-4 flex items-end gap-2 rounded-lg border bg-background p-2 shadow-sm"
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
            placeholder="Ask a question"
            aria-label="Question"
            maxLength={1000}
            rows={1}
            className="min-h-10 resize-none border-0 shadow-none focus-visible:ring-0"
          />
          <Button type="submit" size="icon" disabled={busy || !text.trim()} aria-label="Send">
            {busy ? <Loader2 className="animate-spin" /> : <Send />}
          </Button>
        </form>
      </div>
    </>
  );
}
