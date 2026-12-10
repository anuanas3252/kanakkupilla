import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "@/shared/lib/cn";

// DESIGN 9.1. Sizes are 32, 40 and 48 px, and every size grows to 44 px on a coarse pointer (DS-16).
// The focus ring is 2 px with a 2 px offset, never ember (DS-07, DS-03).
const buttonVariants = cva(
  [
    "inline-flex shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-full text-label",
    "transition-colors duration-120 ease-standard",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
    "disabled:pointer-events-none disabled:opacity-50",
    "pointer-coarse:min-h-11",
  ],
  {
    variants: {
      variant: {
        primary: "bg-primary text-primary-foreground hover:bg-primary-hover active:bg-primary-pressed",
        secondary: "border border-border-strong bg-popover text-secondary-foreground hover:bg-surface-3",
        ghost: "text-muted-foreground hover:bg-surface-3 hover:text-foreground",
        // Filled ember is for the confirm button inside a destructive confirm dialog only (DESIGN 5.2).
        destructive: "bg-ember text-on-ember hover:bg-ember-hover active:bg-ember-pressed",
        link: "rounded-sm text-foreground underline underline-offset-4 hover:text-muted-foreground",
      },
      size: {
        sm: "h-8 px-3",
        md: "h-10 px-4",
        lg: "h-12 px-6",
      },
    },
    compoundVariants: [
      // An inline link sizes to its text, with a 24 px minimum target.
      { variant: "link", class: "h-auto min-h-6 px-0" },
    ],
    defaultVariants: { variant: "primary", size: "md" },
  },
);

export interface ButtonProps extends ComponentProps<"button">, VariantProps<typeof buttonVariants> {
  // Render the child element (for example a router Link) with the button styles.
  asChild?: boolean;
}

export function Button({ className, variant, size, asChild = false, type, ...props }: ButtonProps) {
  const Component = asChild ? Slot : "button";
  return (
    <Component
      // A native button inside a form submits it by default. Say so only when the caller asks. An
      // asChild button renders another element, such as a link, which has no such type.
      type={asChild ? type : (type ?? "button")}
      data-variant={variant ?? "primary"}
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  );
}
