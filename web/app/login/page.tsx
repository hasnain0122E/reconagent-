import { Suspense } from "react";

import { LoginForm } from "./login-form";

function safeNext(value: string | string[] | undefined): string {
  const next = Array.isArray(value) ? value[0] : value;
  // Only a path on this site, never another site (open redirect).
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

async function Form({ searchParams }: { searchParams: PageProps<"/login">["searchParams"] }) {
  const { next } = await searchParams;
  return <LoginForm next={safeNext(next)} demoPassword={process.env.NEXT_PUBLIC_DEMO_PASSWORD ?? ""} />;
}

export default function LoginPage(props: PageProps<"/login">) {
  return (
    <main className="flex min-h-screen items-center justify-center p-4">
      <Suspense fallback={null}>
        <Form searchParams={props.searchParams} />
      </Suspense>
    </main>
  );
}
