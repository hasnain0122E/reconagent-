"use client";

import { CheckCircle2, CircleAlert, Loader2, Upload } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { type FileRejection, useDropzone } from "react-dropzone";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Card, CardContent } from "@/components/ui/card";
import { toApiError } from "@/lib/api";
import { words } from "@/lib/format";

const MAX_BYTES = 10 * 1024 * 1024; // the API refuses bigger files (R-04)
const ACCEPT = { "application/pdf": [".pdf"], "image/png": [".png"], "image/jpeg": [".jpg", ".jpeg"] };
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
          const message = event.message ? `Now: ${words(event.message)}` : `Now: ${words(event.step)}`;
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
      <PageHeader title="Upload invoices" description="PDF, PNG or JPG, up to 10 MB each." />
      <div
        {...getRootProps()}
        className={`flex cursor-pointer flex-col items-center justify-center gap-2 rounded-xl border-2 border-dashed p-12 text-center transition-colors ${
          isDragActive ? "border-primary bg-primary/5" : "hover:bg-muted/50"
        }`}
      >
        <input {...getInputProps()} aria-label="Invoice files" data-testid="upload-input" />
        <Upload className="size-8 text-muted-foreground" aria-hidden />
        <p className="font-medium">{isDragActive ? "Drop the files here" : "Drag invoices here, or click to choose"}</p>
        <p className="text-sm text-muted-foreground">Each file is read, checked against its purchase order and queued.</p>
      </div>
      {items.length > 0 && (
        <ul className="mt-6 flex flex-col gap-2" aria-live="polite">
          {items.map((item) => (
            <li key={item.key}>
              <Card size="sm">
                <CardContent className="flex items-center gap-3">
                  {item.state === "failed" ? (
                    <CircleAlert className="size-5 text-destructive" aria-hidden />
                  ) : item.state === "finished" ? (
                    <CheckCircle2 className="size-5 text-emerald-600" aria-hidden />
                  ) : (
                    <Loader2 className="size-5 animate-spin text-muted-foreground" aria-hidden />
                  )}
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium">{item.name}</p>
                    <p className="text-sm text-muted-foreground" data-testid="upload-state">
                      {item.state === "uploading"
                        ? "Uploading…"
                        : item.state === "processing"
                          ? `Working: ${words(item.step ?? "received")}…`
                          : item.message || (item.state === "finished" ? "Done" : "Failed")}
                    </p>
                  </div>
                  {item.invoiceId && (
                    <Link href={`/invoices/${item.invoiceId}`} className="text-sm font-medium underline">
                      Open invoice
                    </Link>
                  )}
                </CardContent>
              </Card>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
