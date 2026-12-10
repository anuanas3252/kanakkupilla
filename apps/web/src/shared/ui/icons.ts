import {
  CircleCheck,
  CircleDashed,
  Clock,
  Info,
  LoaderCircle,
  type LucideIcon,
  OctagonAlert,
  TriangleAlert,
} from "lucide-react";
import { createElement } from "react";
import { cn } from "@/shared/lib/cn";

export type { LucideIcon };

// DESIGN 5.3: the same state always has the same icon, so the map lives in one place.
export const STATUS_ICONS = {
  critical: OctagonAlert,
  attention: TriangleAlert,
  positive: CircleCheck,
  info: Info,
  pending: LoaderCircle,
  stale: Clock,
  incomplete: CircleDashed,
} as const satisfies Record<string, LucideIcon>;

export type StatusKey = keyof typeof STATUS_ICONS;

// DESIGN 11: 16 px inline and in tables, 20 px in buttons and navigation, 24 px in empty states.
const ICON_PIXELS = { sm: 16, md: 20, lg: 24 } as const;

export interface IconProps {
  icon: LucideIcon;
  size?: keyof typeof ICON_PIXELS;
  className?: string;
}

// The one wrapper for lucide icons: a 1.5 stroke, and always decorative (aria-hidden). An
// icon-only control carries its own aria-label, so the icon never needs a name.
export function Icon({ icon, size = "sm", className }: IconProps) {
  return createElement(icon, {
    size: ICON_PIXELS[size],
    strokeWidth: 1.5,
    "aria-hidden": true,
    className: cn("shrink-0", className),
  });
}
