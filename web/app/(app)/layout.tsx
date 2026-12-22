import { redirect } from "next/navigation";
import { Suspense } from "react";

import { AppShell } from "@/components/app-shell";
import { Skeleton } from "@/components/ui/skeleton";
import { currentUser } from "@/lib/session";

/** Reads the session cookie, so it renders per request inside the Suspense boundary. */
async function SignedIn({ children }: { children: React.ReactNode }) {
  const user = await currentUser();
  if (!user) redirect("/login");
  return <AppShell user={user}>{children}</AppShell>;
}

function ShellFallback() {
  return (
    <div className="flex min-h-screen w-full">
      <aside className="hidden w-56 shrink-0 border-r bg-card p-4 md:block">
        <Skeleton className="h-6 w-32" />
      </aside>
      <main className="flex-1 p-4 md:p-8">
        <Skeleton className="h-8 w-48" />
      </main>
    </div>
  );
}

export default function AppLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<ShellFallback />}>
      <SignedIn>{children}</SignedIn>
    </Suspense>
  );
}
