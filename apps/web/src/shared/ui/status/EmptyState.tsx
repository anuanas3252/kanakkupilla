import type { ReactNode } from "react";
import { Icon, type LucideIcon } from "../icons";

export interface EmptyStateProps {
  icon: LucideIcon;
  // One sentence that says what is empty.
  message: string;
  // The one next action, named as a verb (PRD 12.2).
  action: ReactNode;
}

// DESIGN 9.2: a 24 px icon in `subtle-foreground`, one sentence and one action.
export function EmptyState({ icon, message, action }: EmptyStateProps) {
  return (
    <div className="flex flex-col items-center gap-3 px-6 py-10 text-center">
      <Icon icon={icon} size="lg" className="text-subtle-foreground" />
      <p className="max-w-[72ch] text-body text-muted-foreground">{message}</p>
      {action}
    </div>
  );
}
