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
  { email: "clerk@demo.local", role: "Clerk: uploads and fixes invoices" },
  { email: "approver@demo.local", role: "Approver: up to $5,000, sends emails" },
  { email: "manager@demo.local", role: "Manager: any amount, vendors, payments" },
  { email: "admin@demo.local", role: "Admin: rules and users" },
];

export function LoginForm({ next, demoPassword }: { next: string; demoPassword: string }) {
  const router = useRouter();
  const [error, setError] = useState<string | null>(null);
  const form = useForm<Values>({ resolver: zodResolver(Schema), defaultValues: { email: "", password: "" } });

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
    <Card className="w-full max-w-md">
      <CardHeader>
        <CardTitle className="text-xl">ReconAgent</CardTitle>
        <CardDescription>Sign in to reconcile invoices and payments.</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-6">
        <form onSubmit={form.handleSubmit(submit)} className="flex flex-col gap-4" noValidate>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="email">Email</Label>
            <Input id="email" type="email" autoComplete="username" {...form.register("email")} />
            {errors.email && <p className="text-sm text-destructive">{errors.email.message}</p>}
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="password">Password</Label>
            <Input id="password" type="password" autoComplete="current-password" {...form.register("password")} />
            {errors.password && <p className="text-sm text-destructive">{errors.password.message}</p>}
          </div>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <Button type="submit" disabled={isSubmitting}>
            {isSubmitting ? "Signing in…" : "Sign in"}
          </Button>
        </form>
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium">Demo accounts</p>
          <ul className="flex flex-col gap-1">
            {DEMO_ACCOUNTS.map((account) => (
              <li key={account.email}>
                <button
                  type="button"
                  onClick={() => fillAccount(account.email)}
                  className="w-full rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
                >
                  <span className="font-mono">{account.email}</span>
                  <span className="block text-xs text-muted-foreground">{account.role}</span>
                </button>
              </li>
            ))}
          </ul>
          {!demoPassword && (
            <p className="text-xs text-muted-foreground">The demo password is in the README.</p>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
