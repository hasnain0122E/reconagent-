"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader } from "@/components/page-header";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Skeleton } from "@/components/ui/skeleton";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { useUser } from "@/components/user-context";
import { api, must, type Schemas } from "@/lib/api";
import { moment } from "@/lib/format";
import { canEditVendors } from "@/lib/roles";

type Vendor = Schemas["VendorOut"];
type Form = {
  name: string;
  tax_id: string;
  email: string;
  bank_last4: string;
  status: string;
  payment_terms_days: string;
};
const selectClass =
  "h-8 rounded-lg border border-input bg-background px-2.5 text-sm capitalize text-foreground outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/40";
const EMPTY: Form = {
  name: "",
  tax_id: "",
  email: "",
  bank_last4: "",
  status: "active",
  payment_terms_days: "30",
};

function toForm(vendor: Vendor): Form {
  return {
    name: vendor.name,
    tax_id: vendor.tax_id ?? "",
    email: vendor.email ?? "",
    bank_last4: vendor.bank_last4 ?? "",
    status: vendor.status,
    payment_terms_days: String(vendor.payment_terms_days),
  };
}

function VendorDialog({ vendor, onClose }: { vendor: Vendor | "new"; onClose: () => void }) {
  const client = useQueryClient();
  const [form, setForm] = useState<Form>(vendor === "new" ? EMPTY : toForm(vendor));
  const bankChanged = vendor !== "new" && form.bank_last4 !== (vendor.bank_last4 ?? "");
  const save = useMutation({
    mutationFn: async () => {
      const body = {
        name: form.name,
        tax_id: form.tax_id || null,
        email: form.email || null,
        bank_last4: form.bank_last4 || null,
        status: form.status as Vendor["status"],
        payment_terms_days: Number(form.payment_terms_days),
      };
      if (vendor === "new") return must(await api.POST("/vendors", { body }));
      return must(
        await api.PATCH("/vendors/{vendor_id}", {
          params: { path: { vendor_id: vendor.id } },
          body,
        }),
      );
    },
    onSuccess: (saved) => {
      toast.success(
        saved.hold_until && bankChanged
          ? "Saved. Payments are held for 48 hours."
          : "Vendor saved",
      );
      void client.invalidateQueries({ queryKey: ["vendors"] });
      onClose();
    },
  });
  const set =
    (key: keyof Form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
      setForm({ ...form, [key]: event.target.value });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{vendor === "new" ? "New vendor" : `Edit ${vendor.name}`}</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-3.5"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          {(["name", "tax_id", "email"] as const).map((key) => (
            <div key={key} className="flex flex-col gap-1.5">
              <Label htmlFor={`vendor-${key}`}>
                {{ name: "Name", tax_id: "Tax ID", email: "Billing email" }[key]}
              </Label>
              <Input
                id={`vendor-${key}`}
                required={key === "name"}
                value={form[key]}
                onChange={set(key)}
              />
            </div>
          ))}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="vendor-bank">Bank account, last 4 digits only</Label>
            <Input
              id="vendor-bank"
              inputMode="numeric"
              pattern="[0-9]{4}"
              maxLength={4}
              className="font-mono"
              value={form.bank_last4}
              onChange={set("bank_last4")}
            />
            {bankChanged && (
              <p className="rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-xs text-amber-800">
                Changing bank details holds payments to this vendor for 48 hours (SD-3).
              </p>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="vendor-status">Status</Label>
              <select
                id="vendor-status"
                className={selectClass}
                value={form.status}
                onChange={set("status")}
              >
                <option value="active">active</option>
                <option value="inactive">inactive</option>
                <option value="on_hold">on_hold</option>
              </select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="vendor-terms">Payment terms (days)</Label>
              <Input
                id="vendor-terms"
                type="number"
                min={0}
                max={365}
                value={form.payment_terms_days}
                onChange={set("payment_terms_days")}
              />
            </div>
          </div>
          <DialogFooter>
            <Button type="submit" disabled={save.isPending}>
              Save
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function VendorsPage() {
  const user = useUser();
  const editable = canEditVendors(user.role);
  const [editing, setEditing] = useState<Vendor | "new" | null>(null);
  const { data, dataUpdatedAt } = useQuery({
    queryKey: ["vendors"],
    queryFn: async () => must(await api.GET("/vendors")),
  });
  return (
    <>
      <PageHeader
        title="Vendors"
        description="Only managers change vendors. Bank accounts are always masked to the last 4 digits."
      >
        {editable && (
          <Button onClick={() => setEditing("new")}>
            <Plus aria-hidden="true" /> New vendor
          </Button>
        )}
      </PageHeader>
      {!data ? (
        <Skeleton className="h-64 w-full rounded-xl" />
      ) : (
        <div className="overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Vendor</TableHead>
                <TableHead>Tax ID</TableHead>
                <TableHead>Bank</TableHead>
                <TableHead>Terms</TableHead>
                <TableHead>Status</TableHead>
                <TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((vendor) => {
                const held =
                  vendor.hold_until && new Date(vendor.hold_until).getTime() > dataUpdatedAt;
                return (
                  <TableRow key={vendor.id}>
                    <TableCell>
                      <p className="font-medium text-foreground">{vendor.name}</p>
                      <p className="font-mono text-xs text-muted-foreground">{vendor.email}</p>
                    </TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {vendor.tax_id ?? "—"}
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {vendor.bank_last4 ? `•••• ${vendor.bank_last4}` : "—"}
                    </TableCell>
                    <TableCell className="text-muted-foreground">
                      {vendor.payment_terms_days} days
                    </TableCell>
                    <TableCell>
                      <span
                        className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium capitalize ring-1 ring-inset ${
                          vendor.status === "active"
                            ? "bg-emerald-50 text-emerald-700 ring-emerald-200"
                            : "bg-rose-50 text-rose-700 ring-rose-200"
                        }`}
                      >
                        {vendor.status}
                      </span>
                      {held && (
                        <p className="mt-1 text-xs text-amber-800">
                          Payments held until {moment(vendor.hold_until)}
                        </p>
                      )}
                    </TableCell>
                    <TableCell className="text-right">
                      {editable && (
                        <Button size="sm" variant="outline" onClick={() => setEditing(vendor)}>
                          Edit
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}
      {editing && <VendorDialog vendor={editing} onClose={() => setEditing(null)} />}
    </>
  );
}
