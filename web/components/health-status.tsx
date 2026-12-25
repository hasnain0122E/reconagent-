"use client";

import { useQuery } from "@tanstack/react-query";

import { api, must } from "@/lib/api";

export function HealthStatus() {
  const { data, isPending, isError } = useQuery({
    queryKey: ["health"],
    queryFn: async () => must(await api.GET("/health")),
  });
  if (isPending) {
    return (
      <p className="flex items-center gap-2 text-xs text-slate-400">
        <span className="size-1.5 rounded-full bg-amber-400" aria-hidden="true" />
        Checking API…
      </p>
    );
  }
  if (isError) {
    return (
      <p className="flex items-center gap-2 text-xs text-rose-300">
        <span className="size-1.5 rounded-full bg-rose-500" aria-hidden="true" />
        API unreachable
      </p>
    );
  }
  const healthy = data.status === "ok" && data.db;
  return (
    <p className="flex items-center gap-2 text-xs text-slate-400">
      <span
        className={`size-1.5 rounded-full ${healthy ? "bg-emerald-400" : "bg-amber-400"}`}
        aria-hidden="true"
      />
      <span>
        API {data.status} · DB {data.db ? "connected" : "down"}
      </span>
    </p>
  );
}
