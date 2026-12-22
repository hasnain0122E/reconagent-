"use client";

import { useQuery } from "@tanstack/react-query";

import { api, must } from "@/lib/api";

export function HealthStatus() {
  const { data, isPending, isError } = useQuery({
    queryKey: ["health"],
    queryFn: async () => must(await api.GET("/health")),
  });
  if (isPending) return <p>Checking API…</p>;
  if (isError) return <p>API: unreachable</p>;
  return (
    <p>
      API: {data.status}, DB: {data.db ? "ok" : "down"}
    </p>
  );
}
