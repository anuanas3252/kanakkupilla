import type { CSSProperties } from "react";
import { Toaster as Sonner, type ToasterProps } from "sonner";
// sonner's own rules, as a normal stylesheet. By default sonner adds them at runtime in a <style>
// element, which the CSP blocks (SR-24: no 'unsafe-inline', no nonce). A pnpm patch removes that
// injection, so this import is what styles the toasts. See documents/adr/0001-sonner-runtime-style-injection.md.
import "sonner/dist/styles.css";
import { Icon, STATUS_ICONS } from "../icons";

// Features raise toasts through this re-export, because only shared/ui imports sonner (DS-19).
export { toast } from "sonner";

// sonner reads these variables for the toast fill, text and border. They point at theme tokens,
// so no colour value lives here (DS-02).
const TOAST_VARIABLES = {
  "--normal-bg": "var(--popover)",
  "--normal-text": "var(--popover-foreground)",
  "--normal-border": "var(--border-strong)",
  "--border-radius": "var(--radius-lg)",
} as CSSProperties;

// DESIGN 9.1, Toast: sonner on `popover`. Every type shows an icon, so colour is never the only
// signal (DS-04). sonner announces toasts through a polite live region.
export function Toaster(props: ToasterProps) {
  return (
    <Sonner
      theme="dark"
      // sonner sets its own font family on the list, so Inter needs the important modifier.
      className="font-sans!"
      style={TOAST_VARIABLES}
      icons={{
        success: <Icon icon={STATUS_ICONS.positive} size="sm" />,
        error: <Icon icon={STATUS_ICONS.critical} size="sm" className="text-ember" />,
        warning: <Icon icon={STATUS_ICONS.attention} size="sm" className="text-ember" />,
        info: <Icon icon={STATUS_ICONS.info} size="sm" />,
        loading: <Icon icon={STATUS_ICONS.pending} size="sm" className="motion-safe:animate-spin" />,
      }}
      toastOptions={{
        classNames: {
          toast: "shadow-popover!",
          description: "text-muted-foreground!",
        },
      }}
      {...props}
    />
  );
}
