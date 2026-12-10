import type { ReactNode } from "react";

export interface PageHeaderProps {
  title: string;
  // Page-level actions. The one main action of the view is a primary Button (PRD 12.2).
  actions?: ReactNode;
}

// The page title as the level-one heading, with the page actions on the same line.
export function PageHeader({ title, actions }: PageHeaderProps) {
  return (
    <header className="mb-6 flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-title text-foreground">{title}</h1>
      {actions !== undefined && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  );
}
