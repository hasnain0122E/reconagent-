import type { Role } from "./api";

export const STAFF: readonly Role[] = ["clerk", "approver", "manager"];

export type NavItem = { href: string; label: string; roles: readonly Role[] };

/** Links each role sees. The API still checks every request (G-18). */
export const NAV: readonly NavItem[] = [
  { href: "/dashboard", label: "Dashboard", roles: ["manager"] },
  { href: "/upload", label: "Upload", roles: STAFF },
  { href: "/invoices", label: "Invoices", roles: ["clerk", "approver", "manager", "admin"] },
  { href: "/exceptions", label: "Exceptions", roles: STAFF },
  { href: "/approvals", label: "Approvals", roles: ["approver", "manager"] },
  { href: "/emails", label: "Emails", roles: STAFF },
  { href: "/bank", label: "Bank", roles: ["approver", "manager"] },
  { href: "/assistant", label: "Assistant", roles: ["manager"] },
  { href: "/admin/vendors", label: "Vendors", roles: ["manager"] },
  { href: "/admin/rules", label: "Rules", roles: ["admin"] },
  { href: "/admin/users", label: "Users", roles: ["admin"] },
  { href: "/admin/runs", label: "Agent runs", roles: ["admin"] },
];

export function navFor(role: Role): NavItem[] {
  return NAV.filter((item) => item.roles.includes(role));
}

export function canSee(role: Role, href: string): boolean {
  return navFor(role).some((item) => href === item.href || href.startsWith(`${item.href}/`));
}

export const canExportPayments = (role: Role) => role === "manager";
export const canEditVendors = (role: Role) => role === "manager";
