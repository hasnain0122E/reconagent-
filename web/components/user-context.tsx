"use client";

import { createContext, useContext } from "react";

import type { Me } from "@/lib/api";

const UserContext = createContext<Me | null>(null);

export function UserProvider({ user, children }: { user: Me; children: React.ReactNode }) {
  return <UserContext.Provider value={user}>{children}</UserContext.Provider>;
}

export function useUser(): Me {
  const user = useContext(UserContext);
  if (!user) throw new Error("useUser outside UserProvider");
  return user;
}
