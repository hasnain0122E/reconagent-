import { Suspense } from "react";

import { Skeleton } from "@/components/ui/skeleton";

import { InvoiceView } from "./invoice-view";

async function View({ params }: { params: PageProps<"/invoices/[id]">["params"] }) {
  const { id } = await params;
  return <InvoiceView id={id} />;
}

export default function InvoicePage(props: PageProps<"/invoices/[id]">) {
  return (
    <Suspense fallback={<Skeleton className="h-96 w-full" />}>
      <View params={props.params} />
    </Suspense>
  );
}
