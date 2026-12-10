import { type ClassValue, clsx } from "clsx";
import { extendTailwindMerge } from "tailwind-merge";

// tailwind-merge does not know the type tokens in theme.css (DESIGN 6). Without this list it takes
// `text-caption` for a text colour and drops it when `text-muted-foreground` follows.
const twMerge = extendTailwindMerge({
  extend: {
    theme: { text: ["hero", "figure", "title", "heading", "body", "label", "caption"] },
  },
});

// Joins class names and lets a later Tailwind utility replace an earlier one that sets the same property.
export function cn(...classes: ClassValue[]): string {
  return twMerge(clsx(classes));
}
