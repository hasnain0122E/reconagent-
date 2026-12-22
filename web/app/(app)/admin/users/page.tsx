"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useUser } from "@/components/user-context";
import { api, must, type Role, type Schemas } from "@/lib/api";
import { money } from "@/lib/format";

type User = Schemas["UserAdminOut"];
const ROLES: Role[] = ["clerk", "approver", "manager", "admin"];
const selectClass = "h-8 rounded-lg border bg-background px-2 text-sm";

function useSaveUser() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, change }: { id: string; change: Schemas["UserUpdate"] }) =>
      must(await api.PATCH("/users/{user_id}", { params: { path: { user_id: id } }, body: change })),
    onSuccess: () => {
      toast.success("User updated");
      void client.invalidateQueries({ queryKey: ["users"] });
    },
  });
}

function CreateUser() {
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState({ email: "", name: "", role: "clerk" as Role, password: "", approval_limit: "" });
  const create = useMutation({
    mutationFn: async () =>
      must(
        await api.POST("/users", {
          body: { ...form, approval_limit: form.approval_limit === "" ? null : form.approval_limit },
        }),
      ),
    onSuccess: () => {
      toast.success("User created");
      setOpen(false);
      setForm({ email: "", name: "", role: "clerk", password: "", approval_limit: "" });
      void client.invalidateQueries({ queryKey: ["users"] });
    },
  });
  const set = (key: keyof typeof form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: event.target.value });
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger render={<Button />}>New user</DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New user</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            create.mutate();
          }}
        >
          <div className="flex flex-col gap-1">
            <Label htmlFor="new-email">Email</Label>
            <Input id="new-email" type="email" required value={form.email} onChange={set("email")} />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="new-name">Name</Label>
            <Input id="new-name" required value={form.name} onChange={set("name")} />
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="new-role">Role</Label>
            <select id="new-role" className={selectClass} value={form.role} onChange={set("role")}>
              {ROLES.map((role) => (
                <option key={role} value={role}>
                  {role}
                </option>
              ))}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <Label htmlFor="new-password">Starting password (8+ characters)</Label>
            <Input id="new-password" type="password" autoComplete="new-password" minLength={8} required value={form.password} onChange={set("password")} />
          </div>
          {form.role === "approver" && (
            <div className="flex flex-col gap-1">
              <Label htmlFor="new-limit">Approval limit (empty: the rule setting)</Label>
              <Input id="new-limit" inputMode="decimal" value={form.approval_limit} onChange={set("approval_limit")} />
            </div>
          )}
          <DialogFooter>
            <Button type="submit" disabled={create.isPending}>
              Create
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Row({ user }: { user: User }) {
  const me = useUser();
  const save = useSaveUser();
  const self = me.id === user.id;
  return (
    <TableRow className={user.is_active ? "" : "opacity-60"}>
      <TableCell>
        <p className="font-medium">{user.name}</p>
        <p className="text-xs text-muted-foreground">{user.email}</p>
      </TableCell>
      <TableCell>
        <select
          aria-label={`Role of ${user.name}`}
          className={selectClass}
          value={user.role}
          disabled={self || save.isPending}
          title={self ? "You cannot change your own role" : undefined}
          onChange={(event) => save.mutate({ id: user.id, change: { role: event.target.value as Role } })}
        >
          {ROLES.map((role) => (
            <option key={role} value={role}>
              {role}
            </option>
          ))}
        </select>
      </TableCell>
      <TableCell className="tabular-nums">{user.role === "approver" ? money(user.approval_limit ?? null, "USD") : "—"}</TableCell>
      <TableCell>
        <Button
          size="sm"
          variant="outline"
          disabled={self || save.isPending}
          title={self ? "You cannot disable yourself" : undefined}
          onClick={() => save.mutate({ id: user.id, change: { is_active: !user.is_active } })}
        >
          {user.is_active ? "Disable" : "Enable"}
        </Button>
      </TableCell>
    </TableRow>
  );
}

export default function UsersPage() {
  const { data } = useQuery({ queryKey: ["users"], queryFn: async () => must(await api.GET("/users")) });
  return (
    <>
      <PageHeader title="Users" description="Roles decide what each person may do.">
        <CreateUser />
      </PageHeader>
      {!data ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>User</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Approval limit</TableHead>
                <TableHead>Access</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((user) => (
                <Row key={user.id} user={user} />
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
