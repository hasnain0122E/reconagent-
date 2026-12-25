"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { toApiError } from "@/lib/api";
import { zodResolver } from "@/lib/forms";

const Schema = z.object({
  email: z.string().trim().min(3, "Enter your email"),
  password: z.string().min(1, "Enter your password"),
});
type Values = z.infer<typeof Schema>;

const DEMO_ACCOUNTS = [
  {
    email: "clerk@demo.local",
    badge: "Clerk",
    role: "Uploads and fixes invoices",
    tone: "bg-slate-100 text-slate-700 ring-slate-200",
  },
  {
    email: "approver@demo.local",
    badge: "Approver",
    role: "Up to $5,000, sends dispute emails, bank matches",
    tone: "bg-blue-50 text-blue-700 ring-blue-200",
  },
  {
    email: "manager@demo.local",
    badge: "Manager",
    role: "Any amount, vendors, dashboard, assistant",
    tone: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  },
  {
    email: "admin@demo.local",
    badge: "Admin",
    role: "Rules, users, and agent run logs",
    tone: "bg-amber-50 text-amber-800 ring-amber-200",
  },
];

export function LoginForm({ next, demoPassword }: { next: string; demoPassword: string }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({
    resolver: zodResolver(Schema),
    defaultValues: { email: "", password: "" },
  });

  async function submit(values: Values) {
    setError(null);
    const response = await fetch("/api/login", {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify(values),
    });
    if (!response.ok) {
      setError((await toApiError(response)).message);
      return;
    }
    router.replace(next);
    router.refresh();
  }

  function fillAccount(email: string) {
    form.setValue("email", email);
    if (demoPassword) form.setValue("password", demoPassword);
  }

  const { errors, isSubmitting } = form.formState;
  return (
    <Card className="w-full shadow-[0_8px_30px_rgba(15,23,42,0.06)]">
      <CardHeader className="border-b border-border/70 pb-4">
        <div className="mb-1 flex items-center justify-between gap-2">
          <CardTitle className="text-xl font-semibold tracking-tight">Sign in</CardTitle>
          <span className="rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200">
            Demo data only
          </span>
        </div>
        <CardDescription>Access your BrightLine Accounts Payable workspace.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-6 pt-1">
        <form onSubmit={form.handleSubmit(submit)} className="flex flex-col gap-4" noValidate>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="email">Email</Label>
            <Input
              id="email"
              type="email"
              autoComplete="username"
              placeholder="name@demo.local"
              className="h-9"
              {...form.register("email")}
            />
            {errors.email && <p className="text-xs text-destructive">{errors.email.message}</p>}
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="password">Password</Label>
            <Input
              id="password"
              type="password"
              autoComplete="current-password"
              className="h-9"
              {...form.register("password")}
            />
            {errors.password && (
              <p className="text-xs text-destructive">{errors.password.message}</p>
            )}
          </div>
          {error && (
            <p
              role="alert"
              className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"
            >
              {error}
            </p>
          )}
          <Button type="submit" size="lg" className="w-full" disabled={isSubmitting}>
            {isSubmitting ? "Signing in…" : "Sign in"}
          </Button>
        </form>

        <div className="flex flex-col gap-2.5 border-t border-border/70 pt-5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold text-foreground">Quick-fill demo accounts</p>
            {!demoPassword && (
              <span className="text-[11px] text-muted-foreground">Password in README</span>
            )}
          </div>
          <ul className="grid gap-1.5">
            {DEMO_ACCOUNTS.map((account) => (
              <li key={account.email}>
                <button
                  type="button"
                  onClick={() => fillAccount(account.email)}
                  className="group flex w-full items-center justify-between gap-3 rounded-lg border border-border/70 bg-background/60 px-3 py-2 text-left transition-colors hover:border-primary/40 hover:bg-accent/60"
                >
                  <div className="min-w-0">
                    <span className="block truncate font-mono text-xs font-medium text-foreground">
                      {account.email}
                    </span>
                    <span className="block truncate text-xs text-muted-foreground">
                      {account.role}
                    </span>
                  </div>
                  <span
                    className={`shrink-0 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${account.tone}`}
                  >
                    {account.badge}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </CardContent>
    </Card>
  );
}
