import { Link } from "@tanstack/react-router";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { useState } from "react";
import { cn } from "@/shared/lib/cn";
import { Icon, type LucideIcon } from "../icons";
import { Button } from "../primitives/button";
import { NavBadge } from "./NavBadge";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  // Shown only when it is above zero: the count of things that need attention.
  badge?: number;
}

export interface SidebarProps {
  items: NavItem[];
  className?: string;
}

// DESIGN 8.1. From 1024 px it is a 240 px sidebar that the user can collapse to a 72 px icon rail.
// From 768 to 1023 px it is always the rail. Collapsing lasts until the page reloads, because
// nothing goes into browser storage (FRE-06). Item names stay in the DOM when the rail hides them.
export function Sidebar({ items, className }: SidebarProps) {
  const [collapsed, setCollapsed] = useState(false);
  const label = cn("max-lg:sr-only", collapsed && "sr-only");

  return (
    <nav
      aria-label="Main"
      className={cn(
        "flex w-18 shrink-0 flex-col gap-1 overflow-y-auto border-r border-sidebar-border bg-sidebar p-3",
        collapsed ? "lg:w-18" : "lg:w-60",
        className,
      )}
    >
      <p className={cn("px-2 py-3 text-heading text-foreground", label)}>Kanakkupilla</p>
      <ul className="flex flex-col gap-1">
        {items.map((item) => (
          <li key={item.to}>
            <Link
              to={item.to}
              activeOptions={{ exact: item.to === "/" }}
              className={cn(
                "relative flex h-10 items-center justify-center gap-3 rounded-md text-label text-sidebar-foreground",
                "transition-colors duration-120 ease-standard hover:bg-surface-3 hover:text-foreground",
                "pointer-coarse:min-h-11",
                // The router sets data-status="active" on the link of the current page.
                "data-[status=active]:bg-sidebar-accent data-[status=active]:text-sidebar-accent-foreground",
                !collapsed && "lg:justify-start lg:px-3",
              )}
            >
              <Icon icon={item.icon} size="md" />
              <span className={label}>{item.label}</span>
              {item.badge !== undefined && item.badge > 0 && (
                <NavBadge
                  count={item.badge}
                  className={cn("absolute top-0 right-0", !collapsed && "lg:static lg:ml-auto")}
                />
              )}
            </Link>
          </li>
        ))}
      </ul>
      <Button
        variant="ghost"
        size="sm"
        aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
        className="mt-auto hidden self-end lg:inline-flex"
        onClick={() => {
          setCollapsed((current) => !current);
        }}
      >
        <Icon icon={collapsed ? PanelLeftOpen : PanelLeftClose} size="md" />
      </Button>
    </nav>
  );
}
