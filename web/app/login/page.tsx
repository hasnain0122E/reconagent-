import { CheckCircle2, FileSearch, ShieldCheck } from "lucide-react";
import { Suspense } from "react";

import { LoginForm } from "./login-form";

function safeNext(value: string | string[] | undefined): string {
  const next = Array.isArray(value) ? value[0] : value;
  // Only a relative path on this site, never another host (including /\evil.com bypasses).
  if (
    !next ||
    !next.startsWith("/") ||
    next.startsWith("//") ||
    next.startsWith("/\\") ||
    /[\x00-\x20\\]/.test(next)
  ) {
    return "/";
  }
  return next;
}

async function Form({ searchParams }: { searchParams: PageProps<"/login">["searchParams"] }) {
  const { next } = await searchParams;
  return (
    <LoginForm
      next={safeNext(next)}
      demoPassword={process.env.NEXT_PUBLIC_DEMO_PASSWORD ?? ""}
    />
  );
}

const PILLARS = [
  {
    icon: FileSearch,
    title: "AI reads and explains",
    detail: "Extracts PDF and scan fields, summarizes variances, and drafts dispute emails with cited facts.",
  },
  {
    icon: ShieldCheck,
    title: "Deterministic code checks every rule",
    detail: "Decimal arithmetic, three-way PO/GRN matching, duplicate detection, and append-only audit trails.",
  },
  {
    icon: CheckCircle2,
    title: "Humans sign off on money",
    detail: "Role limits, dual approval over $20,000, and mandatory review before any email or payment.",
  },
];

export default function LoginPage(props: PageProps<"/login">) {
  return (
    <main className="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
      {/* Left architectural ledger panel */}
      <section className="relative hidden flex-col justify-between overflow-hidden bg-sidebar p-10 text-sidebar-foreground lg:flex xl:p-14">
        <div
          className="pointer-events-none absolute inset-0 opacity-[0.07]"
          style={{
            backgroundImage:
              "linear-gradient(to right, #94a3b8 1px, transparent 1px), linear-gradient(to bottom, #94a3b8 1px, transparent 1px)",
            backgroundSize: "48px 48px",
          }}
          aria-hidden="true"
        />
        <div className="relative z-10 flex items-center gap-3">
          <svg width="32" height="32" viewBox="0 0 28 28" fill="none" aria-hidden="true">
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
          <div>
            <p className="text-base font-semibold tracking-tight text-white">ReconAgent</p>
            <p className="text-xs text-slate-400">BrightLine Distribution · Accounts Payable</p>
          </div>
        </div>

        <div className="relative z-10 max-w-lg">
          <h1 className="text-3xl leading-tight font-semibold tracking-tight text-white xl:text-4xl">
            Invoice reconciliation built for financial control.
          </h1>
          <p className="mt-4 text-sm leading-relaxed text-slate-300">
            Review vendor invoices, resolve three-way matching exceptions, approve payments within
            policy, and reconcile bank statements from a single audited ledger.
          </p>

          <ul className="mt-8 flex flex-col gap-5">
            {PILLARS.map(({ icon: Icon, title, detail }) => (
              <li key={title} className="flex items-start gap-3.5">
                <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-white/[0.07] text-teal-300 ring-1 ring-inset ring-white/10">
                  <Icon className="size-4" aria-hidden="true" />
                </div>
                <div>
                  <p className="text-sm font-medium text-white">{title}</p>
                  <p className="mt-0.5 text-xs leading-relaxed text-slate-400">{detail}</p>
                </div>
              </li>
            ))}
          </ul>
        </div>

        <p className="relative z-10 text-xs text-slate-400">
          Demo data only · Sandbox SMTP · No real funds are transferred.
        </p>
      </section>

      {/* Right sign-in column */}
      <section className="flex flex-col items-center justify-center bg-background p-5 sm:p-8">
        <div className="w-full max-w-md">
          <div className="mb-6 flex items-center gap-2.5 lg:hidden">
            <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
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
            <span className="text-base font-semibold tracking-tight">ReconAgent</span>
          </div>
          <Suspense fallback={null}>
            <Form searchParams={props.searchParams} />
          </Suspense>
        </div>
      </section>
    </main>
  );
}
