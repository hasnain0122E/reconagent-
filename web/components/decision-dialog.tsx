"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";

type Props = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description: string;
  confirmLabel: string;
  /** A written reason of at least 5 characters is required (R-22). */
  requireText?: boolean;
  textLabel?: string;
  destructive?: boolean;
  pending?: boolean;
  onConfirm: (text: string) => void;
};

/** Asks for a reason or comment, then confirms a decision. */
export function DecisionDialog(props: Props) {
  const [text, setText] = useState("");
  const tooShort = props.requireText && text.trim().length < 5;
  return (
    <Dialog
      open={props.open}
      onOpenChange={(open) => {
        if (!open) setText("");
        props.onOpenChange(open);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{props.title}</DialogTitle>
          <DialogDescription>{props.description}</DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="decision-text">
            {props.textLabel ?? "Comment"}
            {props.requireText ? " (required)" : " (optional)"}
          </Label>
          <Textarea
            id="decision-text"
            value={text}
            maxLength={2000}
            onChange={(event) => setText(event.target.value)}
          />
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => props.onOpenChange(false)}>
            Cancel
          </Button>
          <Button
            variant={props.destructive ? "destructive" : "default"}
            disabled={tooShort || props.pending}
            onClick={() => props.onConfirm(text.trim())}
          >
            {props.pending ? "Working…" : props.confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
