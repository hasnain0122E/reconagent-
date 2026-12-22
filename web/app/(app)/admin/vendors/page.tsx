"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
type Form = { name: string; tax_id: string; email: string; bank_last4: string; status: string; payment_terms_days: string };
const selectClass = "h-8 rounded-lg border bg-background px-2 text-sm";
const EMPTY: Form = { name: "", tax_id: "", email: "", bank_last4: "", status: "active", payment_terms_days: "30" };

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
      return must(await api.PATCH("/vendors/{vendor_id}", { params: { path: { vendor_id: vendor.id } }, body }));
    },
    onSuccess: (saved) => {
      toast.success(saved.hold_until && bankChanged ? "Saved. Payments are held for 48 hours." : "Vendor saved");
      void client.invalidateQueries({ queryKey: ["vendors"] });
      onClose();
    },
  });
  const set = (key: keyof Form) => (event: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [key]: event.target.value });
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{vendor === "new" ? "New vendor" : `Edit ${vendor.name}`}</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            save.mutate();
          }}
        >
          {(["name", "tax_id", "email"] as const).map((key) => (
            <div key={key} className="flex flex-col gap-1">
              <Label htmlFor={`vendor-${key}`}>{{ name: "Name", tax_id: "Tax ID", email: "Billing email" }[key]}</Label>
              <Input id={`vendor-${key}`} required={key === "name"} value={form[key]} onChange={set(key)} />
            </div>
          ))}
          <div className="flex flex-col gap-1">
            <Label htmlFor="vendor-bank">Bank account, last 4 digits only</Label>
            <Input id="vendor-bank" inputMode="numeric" pattern="[0-9]{4}" maxLength={4} value={form.bank_last4} onChange={set("bank_last4")} />
            {bankChanged && (
              <p className="text-xs text-amber-700">Changing bank details holds payments to this vendor for 48 hours (SD-3).</p>
            )}
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="flex flex-col gap-1">
              <Label htmlFor="vendor-status">Status</Label>
              <select id="vendor-status" className={selectClass} value={form.status} onChange={set("status")}>
                <option value="active">active</option>
                <option value="blocked">blocked</option>
              </select>
            </div>
            <div className="flex flex-col gap-1">
              <Label htmlFor="vendor-terms">Payment terms (days)</Label>
              <Input id="vendor-terms" type="number" min={0} max={365} value={form.payment_terms_days} onChange={set("payment_terms_days")} />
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
      <PageHeader title="Vendors" description="Only managers change vendors. Bank details show the last 4 digits.">
        {editable && <Button onClick={() => setEditing("new")}>New vendor</Button>}
      </PageHeader>
      {!data ? (
        <Skeleton className="h-64 w-full" />
      ) : (
        <div className="rounded-lg border">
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
                const held = vendor.hold_until && new Date(vendor.hold_until).getTime() > dataUpdatedAt;
                return (
                  <TableRow key={vendor.id}>
                    <TableCell>
                      <p className="font-medium">{vendor.name}</p>
                      <p className="text-xs text-muted-foreground">{vendor.email}</p>
                    </TableCell>
                    <TableCell>{vendor.tax_id ?? "—"}</TableCell>
                    <TableCell className="font-mono">{vendor.bank_last4 ? `•••• ${vendor.bank_last4}` : "—"}</TableCell>
                    <TableCell>{vendor.payment_terms_days} days</TableCell>
                    <TableCell>
                      {vendor.status}
                      {held && <p className="text-xs text-amber-700">Payments held until {moment(vendor.hold_until)}</p>}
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
