import type { ComponentProps } from "react";
import { cn } from "@/shared/lib/cn";

// DESIGN 9.1: `popover` fill, `input` border, 10 px radius and 40 px height. FormField sets
// aria-invalid, and the ember border follows from it (UX-05).
export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "h-10 w-full min-w-0 rounded-md border border-input bg-popover px-3 text-body text-foreground",
        "placeholder:text-subtle-foreground",
        "transition-colors duration-120 ease-standard",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        "aria-invalid:border-ember",
        "disabled:cursor-not-allowed disabled:opacity-50",
        "pointer-coarse:min-h-11",
        className,
      )}
      {...props}
    />
  );
}
