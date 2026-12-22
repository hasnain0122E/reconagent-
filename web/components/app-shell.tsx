"use client";

import { LogOut, Menu, ReceiptText } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";

import { HealthStatus } from "@/components/health-status";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { UserProvider } from "@/components/user-context";
import type { Me } from "@/lib/api";
import { navFor } from "@/lib/roles";

function Nav({ user }: { user: Me }) {
  const pathname = usePathname();
  return (
    <nav className="flex flex-col gap-1" aria-label="Main">
      {navFor(user.role).map((item) => {
        const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
        return (
          <Link
            key={item.href}
            href={item.href}
            aria-current={active ? "page" : undefined}
            className={`rounded-md px-3 py-2 text-sm ${
              active ? "bg-primary text-primary-foreground" : "hover:bg-muted"
            }`}
          >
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
  return (
    <div className="flex h-full flex-col gap-6 p-4">
      <Link href="/invoices" className="flex items-center gap-2 font-semibold">
        <ReceiptText className="size-5" aria-hidden /> ReconAgent
      </Link>
      <Nav user={user} />
      <div className="mt-auto flex flex-col gap-3 text-sm">
        <div>
          <p className="font-medium">{user.name}</p>
          <p className="text-muted-foreground capitalize" data-testid="user-role">
            {user.role}
          </p>
        </div>
        <Button variant="outline" size="sm" onClick={logout}>
          <LogOut aria-hidden /> Log out
        </Button>
        <div className="text-xs text-muted-foreground">
          <HealthStatus />
        </div>
      </div>
    </div>
  );
}

export function AppShell({ user, children }: { user: Me; children: React.ReactNode }) {
  return (
    <UserProvider user={user}>
      <div className="flex min-h-screen w-full">
        <aside className="hidden w-56 shrink-0 border-r bg-card md:block">
          <Sidebar user={user} />
        </aside>
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex items-center gap-2 border-b p-2 md:hidden">
            <Sheet>
              <SheetTrigger render={<Button variant="ghost" size="icon" aria-label="Open menu" />}>
                <Menu />
              </SheetTrigger>
              <SheetContent side="left" className="w-64 p-0">
                <SheetTitle className="sr-only">Menu</SheetTitle>
                <Sidebar user={user} />
              </SheetContent>
            </Sheet>
            <span className="font-semibold">ReconAgent</span>
          </header>
          <main className="flex-1 p-4 md:p-8">{children}</main>
        </div>
      </div>
    </UserProvider>
  );
}
