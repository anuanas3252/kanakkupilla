import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { Button } from "../primitives/button";
import { Icon, STATUS_ICONS } from "../icons";

export interface ErrorStateProps {
  // The problem title from the server, in plain words.
  title: string;
  // What the user can do next.
  nextStep: string;
  // The request's correlation ID. Support uses it to find the failed request.
  correlationId?: string;
}

type CopyState = "idle" | "copied" | "failed";

const COPY_MESSAGES: Record<CopyState, string> = {
  idle: "",
  copied: "Correlation ID copied",
  failed: "Could not copy. Select the ID and copy it by hand.",
};

// DESIGN 9.2: the problem title, what to do next, and the correlation ID with a copy button. It
// shows no technical detail (PRD 12.2). An error that blocks the page is announced assertively.
export function ErrorState({ title, nextStep, correlationId }: ErrorStateProps) {
  const [copyState, setCopyState] = useState<CopyState>("idle");

  async function copy(id: string) {
    try {
      await navigator.clipboard.writeText(id);
      setCopyState("copied");
    } catch {
      // No clipboard in an insecure context, or the user denied it. The ID stays on screen.
      setCopyState("failed");
    }
  }

  return (
    <div role="alert" className="flex flex-col items-start gap-3 px-6 py-10">
      <Icon icon={STATUS_ICONS.critical} size="lg" className="text-ember" />
      <h2 className="text-heading text-foreground">{title}</h2>
      <p className="max-w-[72ch] text-body text-muted-foreground">{nextStep}</p>
      {correlationId !== undefined && (
        <div className="flex flex-wrap items-center gap-2 text-caption text-muted-foreground">
          <span>Correlation ID</span>
          <code className="rounded-sm bg-popover px-2 py-1 text-foreground select-all">{correlationId}</code>
          <Button
            variant="ghost"
            size="sm"
            aria-label="Copy correlation ID"
            onClick={() => {
              void copy(correlationId);
            }}
          >
            <Icon icon={copyState === "copied" ? Check : Copy} size="sm" />
            Copy
          </Button>
          <span role="status" className="sr-only">
            {COPY_MESSAGES[copyState]}
          </span>
        </div>
      )}
    </div>
  );
}
