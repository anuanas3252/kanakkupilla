// The public surface of the UI layer. Features import UI only from here (DS-19), and only this
// folder imports Radix, sonner and the other UI libraries.

export { cn } from "@/shared/lib/cn";
export { Icon, STATUS_ICONS, type IconProps, type LucideIcon, type StatusKey } from "./icons";

export { AppShell, type AppShellProps } from "./layout/AppShell";
export { BottomTabs, type BottomTabsProps } from "./layout/BottomTabs";
export { PageHeader, type PageHeaderProps } from "./layout/PageHeader";
export { Sidebar, type NavItem, type SidebarProps } from "./layout/Sidebar";

export { Button, type ButtonProps } from "./primitives/button";
export {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./primitives/dialog";
export { FormField, type FormFieldProps } from "./primitives/form-field";
export { Input } from "./primitives/input";
export { Label } from "./primitives/label";
export { Toaster, toast } from "./primitives/toaster";

export { Alert, type AlertProps, type AlertTone } from "./status/Alert";
export { EmptyState, type EmptyStateProps } from "./status/EmptyState";
export { ErrorState, type ErrorStateProps } from "./status/ErrorState";
export { StatusBadge, type StatusBadgeProps } from "./status/StatusBadge";
