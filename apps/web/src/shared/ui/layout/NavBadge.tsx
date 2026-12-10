import { cn } from "@/shared/lib/cn";

// The count of things in a nav item that need attention (DESIGN 8.1). The number is for the eye.
// Screen readers get the same fact as words, so the count is never read as a bare digit.
export function NavBadge({ count, className }: { count: number; className?: string }) {
  return (
    <>
      <span
        aria-hidden="true"
        className={cn(
          "inline-flex h-5 min-w-5 items-center justify-center rounded-full bg-ember-wash px-1.5 text-caption font-medium text-ember",
          className,
        )}
      >
        {count}
      </span>
      <span className="sr-only">{`${String(count)} need attention`}</span>
    </>
  );
}
