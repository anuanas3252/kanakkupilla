import type { ReactNode } from "react";
import { cn } from "@/shared/lib/cn";
import { Icon, STATUS_ICONS, type StatusKey } from "../icons";

export type AlertTone = Extract<StatusKey, "critical" | "attention" | "positive" | "info">;

// Ember appears only on the tones DESIGN 5.2 lists for it: a failed sign-in check or job
// (critical) and a thing that needs a look (attention). Good news and notes stay neutral.
const TONE_STYLES: Record<AlertTone, { box: string; accent: string }> = {
  critical: { box: "border-ember bg-ember-wash", accent: "text-ember" },
  attention: { box: "border-border bg-ember-wash", accent: "text-ember" },
  positive: { box: "border-border bg-surface-3", accent: "text-foreground" },
  info: { box: "border-border bg-surface-3", accent: "text-muted-foreground" },
};

export interface AlertProps {
  tone: AlertTone;
  title: string;
  children?: ReactNode;
}

// An inline message with an icon, a title and an optional body (DS-04). Critical and attention
// alerts are announced assertively, because they stop or warn the user. The others are polite.
export function Alert({ tone, title, children }: AlertProps) {
  const styles = TONE_STYLES[tone];
  return (
    <div
      role={tone === "critical" || tone === "attention" ? "alert" : "status"}
      data-tone={tone}
      className={cn("flex items-start gap-3 rounded-lg border p-4", styles.box)}
    >
      <Icon icon={STATUS_ICONS[tone]} size="md" className={styles.accent} />
      <div className="flex min-w-0 flex-col gap-1">
        <p className={cn("text-label", styles.accent)}>{title}</p>
        {children !== undefined && <div className="max-w-[72ch] text-body text-muted-foreground">{children}</div>}
      </div>
    </div>
  );
}
