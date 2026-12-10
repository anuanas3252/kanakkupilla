import { Copy } from "lucide-react";
import { useState } from "react";
import { Button, Icon } from "@/shared/ui";

type CopyState = "idle" | "copied" | "failed";

// What the status region says. It never holds the copied value, so a screen reader announces the
// result and the secret stays out of the live region.
const MESSAGES: Record<CopyState, string> = {
  idle: "",
  copied: "Copied",
  failed: "Could not copy. Select the text and copy it by hand.",
};

export interface CopyButtonProps {
  label: string;
  value: string;
}

// Copies `value` to the clipboard. A page with no clipboard (an insecure context) or a refused
// request says so, and the text stays on the page to copy by hand. It never throws.
export function CopyButton({ label, value }: CopyButtonProps) {
  const [state, setState] = useState<CopyState>("idle");

  async function copy() {
    try {
      // A page in an insecure context has no clipboard: `navigator.clipboard` is undefined, the call
      // throws, and the copy ends as a failed one like a refusal does.
      await navigator.clipboard.writeText(value);
      setState("copied");
    } catch {
      setState("failed");
    }
  }

  return (
    <span className="inline-flex flex-wrap items-center gap-2">
      <Button
        variant="secondary"
        size="sm"
        onClick={() => {
          void copy();
        }}
      >
        <Icon icon={Copy} size="sm" />
        {label}
      </Button>
      <span role="status" className="text-caption text-muted-foreground">
        {MESSAGES[state]}
      </span>
    </span>
  );
}
