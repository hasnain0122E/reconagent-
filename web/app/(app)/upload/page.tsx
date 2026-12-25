"use client";

import { ArrowUpRight, CheckCircle2, CircleAlert, FileText, Loader2, Upload } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { type FileRejection, useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { toApiError } from "@/lib/api";
import { words } from "@/lib/format";

const MAX_BYTES = 10 * 1024 * 1024; // the API refuses bigger files (R-04)
const ACCEPT = {
  "application/pdf": [".pdf"],
  "image/png": [".png"],
  "image/jpeg": [".jpg", ".jpeg"],
};
const FINAL = new Set(["waiting", "done", "failed"]);

type Item = {
  key: string;
  name: string;
  state: "uploading" | "processing" | "finished" | "failed";
  step?: string;
  message?: string;
  invoiceId?: string;
};

type Event = { step: string; status: string; message: string };

function isEvent(value: unknown): value is Event {
  return typeof value === "object" && value !== null && "step" in value && "status" in value;
}

export default function UploadPage() {
  const [items, setItems] = useState<Item[]>([]);
  const sources = useRef(new Map<string, EventSource>());

  const update = useCallback((key: string, change: Partial<Item>) => {
    setItems((all) => all.map((item) => (item.key === key ? { ...item, ...change } : item)));
  }, []);

  useEffect(() => {
    const open = sources.current;
    return () => open.forEach((source) => source.close());
  }, []);

  const follow = useCallback(
    (key: string, invoiceId: string) => {
      // Live progress (SSE) through the proxy, which adds the login token.
      const source = new EventSource(`/api/proxy/invoices/${invoiceId}/events`);
      sources.current.set(key, source);
      source.onmessage = (message) => {
        const event: unknown = JSON.parse(message.data);
        if (!isEvent(event)) return;
        update(key, { step: event.step, message: event.message });
        if (FINAL.has(event.status)) {
          const message = event.message
            ? `Now: ${words(event.message)}`
            : `Now: ${words(event.step)}`;
          update(key, { state: event.status === "failed" ? "failed" : "finished", message });
          source.close();
        }
      };
      source.onerror = () => {
        source.close();
        update(key, { state: "finished", message: "Open the invoice to see where it stands." });
      };
    },
    [update],
  );

  const send = useCallback(
    async (file: File, key: string) => {
      const body = new FormData();
      body.append("files", file);
      const response = await fetch("/api/proxy/invoices", { method: "POST", body });
      if (!response.ok) {
        const error = await toApiError(response);
        update(key, { state: "failed", message: error.message });
        toast.error(`${file.name}: ${error.message}`);
        return;
      }
      const { invoice_id: invoiceId } = (await response.json()) as { invoice_id: string };
      update(key, { state: "processing", invoiceId, step: "received" });
      follow(key, invoiceId);
    },
    [follow, update],
  );

  const onDrop = useCallback(
    (accepted: File[], rejected: FileRejection[]) => {
      for (const { file, errors } of rejected) {
        toast.error(`${file.name}: ${errors[0]?.message ?? "not accepted"}`);
      }
      const added = accepted.map((file) => ({
        file,
        item: { key: crypto.randomUUID(), name: file.name, state: "uploading" as const },
      }));
      setItems((all) => [...added.map(({ item }) => item), ...all]);
      for (const { file, item } of added) void send(file, item.key);
    },
    [send],
  );

  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    onDrop,
    accept: ACCEPT,
    maxSize: MAX_BYTES,
  });

  return (
    <>
      <PageHeader
        title="Upload invoices"
        description="Drop vendor PDFs or scanned photos. Each file is extracted, checked against its PO and GRN, and routed for review."
      />
      <div className="mx-auto flex max-w-3xl flex-col gap-6">
        <div
          {...getRootProps()}
          className={`group flex cursor-pointer flex-col items-center justify-center gap-3 rounded-2xl border-2 border-dashed bg-card px-8 py-14 text-center shadow-[0_1px_2px_rgba(15,23,42,0.04)] transition-colors ${
            isDragActive
              ? "border-primary bg-accent/60"
              : "border-border hover:border-primary/50 hover:bg-accent/25"
          }`}
        >
          <input {...getInputProps()} aria-label="Invoice files" data-testid="upload-input" />
          <div
            className={`flex size-12 items-center justify-center rounded-xl ring-1 ring-inset transition-colors ${
              isDragActive
                ? "bg-primary text-primary-foreground ring-primary"
                : "bg-blue-50 text-blue-700 ring-blue-200/80 group-hover:bg-primary group-hover:text-primary-foreground"
            }`}
            aria-hidden="true"
          >
            <Upload className="size-5" />
          </div>
          <div>
            <p className="text-base font-semibold text-foreground">
              {isDragActive ? "Drop the files to start processing" : "Drag invoices here, or click to choose"}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              Files are hashed for duplicates, masked for bank numbers, and matched automatically.
            </p>
          </div>
          <div className="mt-1 flex flex-wrap items-center justify-center gap-2 text-xs text-muted-foreground">
            {["PDF", "PNG", "JPG", "Up to 10 MB", "Max 20 pages"].map((spec) => (
              <span
                key={spec}
                className="rounded-md bg-muted px-2 py-0.5 font-mono text-[11px] font-medium text-foreground/80"
              >
                {spec}
              </span>
            ))}
          </div>
        </div>

        {items.length > 0 && (
          <section className="flex flex-col gap-2.5" aria-live="polite">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-foreground">
                Upload queue ({items.length})
              </h2>
            </div>
            <ul className="flex flex-col gap-2.5">
              {items.map((item) => (
                <li key={item.key}>
                  <Card size="sm">
                    <CardContent className="flex items-center gap-3.5">
                      <div
                        className={`flex size-9 shrink-0 items-center justify-center rounded-lg ring-1 ring-inset ${
                          item.state === "failed"
                            ? "bg-rose-50 text-rose-700 ring-rose-200"
                            : item.state === "finished"
                              ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                              : "bg-blue-50 text-blue-700 ring-blue-200"
                        }`}
                        aria-hidden="true"
                      >
                        {item.state === "failed" ? (
                          <CircleAlert className="size-4" />
                        ) : item.state === "finished" ? (
                          <CheckCircle2 className="size-4" />
                        ) : (
                          <Loader2 className="size-4 animate-spin" />
                        )}
                      </div>
                      <div className="min-w-0 flex-1">
                        <p className="flex items-center gap-1.5 truncate text-sm font-medium text-foreground">
                          <FileText className="size-3.5 shrink-0 text-muted-foreground" aria-hidden="true" />
                          <span className="truncate">{item.name}</span>
                        </p>
                        <p className="mt-0.5 text-xs text-muted-foreground" data-testid="upload-state">
                          {item.state === "uploading"
                            ? "Uploading…"
                            : item.state === "processing"
                              ? `Working: ${words(item.step ?? "received")}…`
                              : item.message || (item.state === "finished" ? "Done" : "Failed")}
                        </p>
                      </div>
                      {item.invoiceId && (
                        <Link
                          href={`/invoices/${item.invoiceId}`}
                          className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-accent hover:text-primary"
                        >
                          Open invoice
                          <ArrowUpRight className="size-3.5" aria-hidden="true" />
                        </Link>
                      )}
                    </CardContent>
                  </Card>
                </li>
              ))}
            </ul>
          </section>
        )}
      </div>
    </>
  );
}
