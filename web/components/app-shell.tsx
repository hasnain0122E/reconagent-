"use client";

import {
  Activity,
  AlertCircle,
  Building2,
  CheckCircle2,
  FileText,
  Landmark,
  LayoutDashboard,
  LogOut,
  Mail,
  Menu,
  MessageSquareText,
  SlidersHorizontal,
  Upload,
  Users,
  type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

import { HealthStatus } from "@/components/health-status";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { UserProvider } from "@/components/user-context";
import type { Me } from "@/lib/api";
import { navFor } from "@/lib/roles";

const NAV_ICONS: Record<string, LucideIcon> = {
  "/dashboard": LayoutDashboard,
  "/upload": Upload,
  "/invoices": FileText,
  "/exceptions": AlertCircle,
  "/approvals": CheckCircle2,
  "/emails": Mail,
  "/bank": Landmark,
  "/assistant": MessageSquareText,
  "/admin/vendors": Building2,
  "/admin/rules": SlidersHorizontal,
  "/admin/users": Users,
  "/admin/runs": Activity,
};

function BrandMark() {
  return (
    <svg
      width="28"
      height="28"
      viewBox="0 0 28 28"
      fill="none"
      aria-hidden="true"
      className="shrink-0"
    >
      <rect width="28" height="28" rx="7" fill="#1D4ED8" />
      <path
        d="M8.5 9.5H19.5M8.5 14H15.5M8.5 18.5H13"
        stroke="white"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path
        d="M16 17.75L17.75 19.5L21 15.75"
        stroke="#5EEAD4"
        strokeWidth="2"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function initials(name: string): string {
  const parts = name.trim().split(/\s+/);
  return parts
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() ?? "")
    .join("");
}

function Nav({ user }: { user: Me }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-col gap-0.5" aria-label="Main">
      {navFor(user.role).map((item) => {
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        const Icon = NAV_ICONS[item.href] ?? FileText;
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={`group relative flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
              active
                ? "bg-sidebar-accent text-white"
                : "text-slate-300 hover:bg-white/5 hover:text-white"
            }`}
          >
            {active && (
              <span
                className="absolute inset-y-1.5 left-0 w-0.5 rounded-r-full bg-blue-400"
                aria-hidden="true"
              />
            )}
            <Icon
              className={`size-4 shrink-0 transition-colors ${
                active ? "text-blue-400" : "text-slate-400 group-hover:text-slate-200"
              }`}
              aria-hidden="true"
            />
            {item.label}
          </Link>
        );
      })}
    </nav>
  );
}

function Sidebar({ user }: { user: Me }) {
  const router = useRouter();
  async function logout() {
    await fetch("/api/logout", { method: "POST" });
    router.replace("/login");
    router.refresh();
  }
  const home = user.role === "manager" ? "/dashboard" : "/invoices";
  return (
    <div className="flex h-full flex-col bg-sidebar text-sidebar-foreground">
      <div className="border-b border-sidebar-border px-4 py-4">
        <Link href={home} className="flex items-center gap-2.5">
          <BrandMark />
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold tracking-tight text-white">ReconAgent</p>
            <p className="truncate text-[11px] text-slate-400">BrightLine AP</p>
          </div>
        </Link>
      </div>

      <div className="flex-1 overflow-y-auto px-3 py-4">
        <Nav user={user} />
      </div>

      <div className="border-t border-sidebar-border p-3">
        <div className="mb-3 flex items-center gap-2.5 rounded-lg bg-white/[0.04] px-2.5 py-2">
          <div
            className="flex size-8 shrink-0 items-center justify-center rounded-md bg-blue-500/20 text-xs font-semibold text-blue-300 ring-1 ring-inset ring-blue-400/20"
            aria-hidden="true"
          >
            {initials(user.name)}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm font-medium text-white">{user.name}</p>
            <p className="truncate text-xs text-slate-400 capitalize" data-testid="user-role">
              {user.role}
            </p>
          </div>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={logout}
          className="w-full justify-start gap-2 text-slate-300 hover:bg-white/10 hover:text-white"
        >
          <LogOut className="size-3.5" aria-hidden="true" /> Log out
        </Button>
        <div className="mt-2.5 px-2">
          <HealthStatus />
        </div>
      </div>
    </div>
  );
}

export function AppShell({ user, children }: { user: Me; children: React.ReactNode }) {
  return (
    <UserProvider user={user}>
      <div className="flex min-h-screen w-full bg-background">
        <aside className="sticky top-0 hidden h-screen w-60 shrink-0 border-r border-sidebar-border bg-sidebar md:block">
          <Sidebar user={user} />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-20 flex items-center gap-3 border-b bg-card/95 px-3 py-2.5 backdrop-blur-sm md:hidden">
            <Sheet>
              <SheetTrigger
                render={<Button variant="ghost" size="icon" aria-label="Open menu" />}
              >
                <Menu className="size-5" aria-hidden="true" />
              </SheetTrigger>
              <SheetContent side="left" className="w-64 border-r-0 bg-sidebar p-0">
                <SheetTitle className="sr-only">Menu</SheetTitle>
                <Sidebar user={user} />
              </SheetContent>
            </Sheet>
            <div className="flex items-center gap-2">
              <BrandMark />
              <span className="text-sm font-semibold tracking-tight">ReconAgent</span>
            </div>
          </header>
          <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 lg:px-8 lg:py-7">
            {children}
          </main>
        </div>
      </div>
    </UserProvider>
  );
}
