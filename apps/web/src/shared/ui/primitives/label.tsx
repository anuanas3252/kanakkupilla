import * as LabelPrimitive from "@radix-ui/react-label";
import type { ComponentProps } from "react";
import { cn } from "@/shared/lib/cn";

// Form labels use the `label` type token (DESIGN 6) and are always visible (DESIGN 13).
export function Label({ className, ...props }: ComponentProps<typeof LabelPrimitive.Root>) {
  return <LabelPrimitive.Root className={cn("text-label text-foreground", className)} {...props} />;
}
