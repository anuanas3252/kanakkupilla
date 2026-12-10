import { cn } from "@/shared/lib/cn";
import { Icon, STATUS_ICONS, type StatusKey } from "../icons";

// DESIGN 5.3. Ember marks only what DESIGN 5.2 lists: critical and incomplete are filled ember
// with `on-ember` text (DS-06), attention and stale are ember text on `ember-wash`, and the rest
// stay neutral.
const STATUS_STYLES: Record<StatusKey, string> = {
  critical: "bg-ember text-on-ember",
  incomplete: "bg-ember text-on-ember",
  attention: "bg-ember-wash text-ember",
  stale: "bg-ember-wash text-ember",
  positive: "bg-surface-3 text-foreground",
  info: "bg-surface-3 text-muted-foreground",
  pending: "bg-surface-3 text-muted-foreground",
};

export interface StatusBadgeProps {
  status: StatusKey;
  label: string;
}

// A status always shows its icon and its label as well as its colour (DS-04, UX-04). The pending
// icon turns only when motion is allowed.
export function StatusBadge({ status, label }: StatusBadgeProps) {
  return (
    <span
      data-status={status}
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-caption font-medium",
        STATUS_STYLES[status],
      )}
    >
      <Icon icon={STATUS_ICONS[status]} size="sm" className={status === "pending" ? "motion-safe:animate-spin" : undefined} />
      <span>{label}</span>
    </span>
  );
}
