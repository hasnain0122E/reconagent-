import { redirect } from "next/navigation";
import { Suspense } from "react";

import { currentUser } from "@/lib/session";

const HOME = { clerk: "/upload", approver: "/approvals", manager: "/dashboard", admin: "/admin/rules" };

async function GoHome(): Promise<null> {
  const user = await currentUser();
  redirect(user ? HOME[user.role] : "/login");
}

export default function Home() {
  return (
    <Suspense fallback={null}>
      <GoHome />
    </Suspense>
  );
}
