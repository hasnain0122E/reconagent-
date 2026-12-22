"use client";

import type { ComponentProps } from "react";

import { Button } from "@/components/ui/button";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { ActionOption } from "@/lib/api";

type Props = ComponentProps<typeof Button> & {
  /** The API's verdict for this user. Missing: the action is not offered now. */
  option?: ActionOption;
};

/** A button the API allows or not. When not, it is disabled and says why (spec 06 UX rule). */
export function GuardedButton({ option, children, disabled, ...props }: Props) {
  if (!option) return null;
  if (option.allowed && !disabled) return <Button {...props}>{children}</Button>;
  const reason = option.reason ?? "Not available now";
  return (
    <Tooltip>
      <TooltipTrigger render={<span tabIndex={0} className="inline-flex" aria-label={reason} />}>
        <Button {...props} disabled>
          {children}
        </Button>
      </TooltipTrigger>
      <TooltipContent>{option.allowed ? "Working…" : reason}</TooltipContent>
    </Tooltip>
  );
}

export function optionFor(options: ActionOption[] | undefined, action: string) {
  return options?.find((option) => option.action === action);
}
