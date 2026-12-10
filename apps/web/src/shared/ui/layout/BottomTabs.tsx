import { Link } from "@tanstack/react-router";
import { cn } from "@/shared/lib/cn";
import { Icon } from "../icons";
import { NavBadge } from "./NavBadge";
import type { NavItem } from "./Sidebar";

export interface BottomTabsProps {
  items: NavItem[];
  className?: string;
}

// DESIGN 8.1: the phone navigation, a tab bar along the bottom edge. AppShell pins it and shows
// it below 768 px. The caller chooses which items are tabs.
export function BottomTabs({ items, className }: BottomTabsProps) {
  return (
    <nav aria-label="Main tabs" className={cn("border-t border-border bg-background", className)}>
      <ul className="flex">
        {items.map((item) => (
          <li key={item.to} className="flex-1">
            <Link
              to={item.to}
              activeOptions={{ exact: item.to === "/" }}
              className="flex min-h-14 flex-col items-center justify-center gap-0.5 text-caption text-muted-foreground transition-colors duration-120 ease-standard data-[status=active]:text-foreground"
            >
              <span className="relative">
                <Icon icon={item.icon} size="md" />
                {item.badge !== undefined && item.badge > 0 && (
                  <NavBadge count={item.badge} className="absolute -top-2.5 left-4" />
                )}
              </span>
              <span>{item.label}</span>
            </Link>
          </li>
        ))}
      </ul>
    </nav>
  );
}
