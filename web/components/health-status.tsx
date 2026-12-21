"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "@/lib/api";

export function HealthStatus() {
  const { data, isPending, isError } = useQuery({
    queryKey: ["health"],
    queryFn: async () => {
      const { data, error } = await api.GET("/health");
      if (error || !data) throw new Error("health check failed");
      return data;
    },
  });

  if (isPending) return <p>Checking API…</p>;
  if (isError) return <p>API: unreachable</p>;
  return (
    <p>
      API: {data.status}, DB: {data.db ? "ok" : "down"}
    </p>
  );
}
