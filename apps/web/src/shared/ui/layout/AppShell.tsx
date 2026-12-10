import type { ReactNode } from "react";
import { BottomTabs } from "./BottomTabs";
import { type NavItem, Sidebar } from "./Sidebar";

export interface AppShellProps {
  nav: NavItem[];
  children: ReactNode;
}

const MAIN_ID = "main-content";

// DESIGN 8.1. From 768 px the Sidebar is a column beside the content. Below 768 px there is a top
// bar and the BottomTabs. The content is at most 1440 px wide, with 32, 24 and 16 px of padding on
// desktop, tablet and phone. Landmarks: a skip link first, then header (phones), nav and main (DESIGN 13).
export function AppShell({ nav, children }: AppShellProps) {
  return (
    <div className="min-h-dvh bg-background text-foreground md:flex">
      <a
        href={`#${MAIN_ID}`}
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-md focus:bg-popover focus:px-4 focus:py-2 focus:text-label focus:text-foreground"
      >
        Skip to main content
      </a>
      <Sidebar items={nav} className="sticky top-0 hidden h-dvh md:flex" />
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 items-center border-b border-border px-4 md:hidden">
          <span className="text-heading">Kanakkupilla</span>
        </header>
        <main
          id={MAIN_ID}
          tabIndex={-1}
          className="mx-auto w-full max-w-360 flex-1 p-4 pb-24 md:p-6 md:pb-6 lg:p-8"
        >
          {children}
        </main>
      </div>
      <div className="fixed inset-x-0 bottom-0 z-40 md:hidden">
        <BottomTabs items={nav} />
      </div>
    </div>
  );
}
