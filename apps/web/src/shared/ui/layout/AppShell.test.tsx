import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Landmark, Settings, Sun } from "lucide-react";
import { describe, expect, it } from "vitest";
import { renderInRouter } from "@/test/renderInRouter";
import { AppShell } from "./AppShell";
import { BottomTabs } from "./BottomTabs";
import { PageHeader } from "./PageHeader";
import { Sidebar, type NavItem } from "./Sidebar";

const NAV: NavItem[] = [
  { to: "/", label: "Today", icon: Sun, badge: 3 },
  { to: "/accounts", label: "Accounts", icon: Landmark },
  { to: "/settings", label: "Settings", icon: Settings },
];
const ROUTES = NAV.map((item) => item.to);

describe("AppShell", () => {
  it("renders nav and main landmarks", async () => {
    await renderInRouter(
      <AppShell nav={NAV}>
        <p>Page content</p>
      </AppShell>,
      { routes: ROUTES, at: "/accounts" },
    );

    const main = screen.getByRole("main");
    expect(main).toHaveTextContent("Page content");
    expect(main).toHaveAttribute("id", "main-content");
    expect(screen.getByRole("banner")).toBeInTheDocument();

    const sidebar = screen.getByRole("navigation", { name: "Main" });
    const tabs = screen.getByRole("navigation", { name: "Main tabs" });
    for (const nav of [sidebar, tabs]) {
      expect(within(nav).getAllByRole("link")).toHaveLength(NAV.length);
      expect(within(nav).getByRole("link", { name: "Accounts" })).toHaveAttribute("aria-current", "page");
      expect(within(nav).getByRole("link", { name: "Settings" })).not.toHaveAttribute("aria-current");
    }
  });

  it("puts a skip link first, and it targets the main landmark", async () => {
    const user = userEvent.setup();
    await renderInRouter(
      <AppShell nav={NAV}>
        <p>Page content</p>
      </AppShell>,
      { routes: ROUTES },
    );

    await user.tab();
    const skip = screen.getByRole("link", { name: "Skip to main content" });
    expect(skip).toHaveFocus();
    expect(skip).toHaveAttribute("href", "#main-content");
    expect(screen.getByRole("main")).toHaveAttribute("id", "main-content");
  });
});

describe("Sidebar", () => {
  it("fills the current page's item and leaves the others plain", async () => {
    await renderInRouter(<Sidebar items={NAV} />, { routes: ROUTES, at: "/accounts" });
    // The router sets data-status on the link of the current page, and the fill follows from it.
    const current = screen.getByRole("link", { name: "Accounts" });
    expect(current).toHaveAttribute("data-status", "active");
    expect(current).toHaveClass("data-[status=active]:bg-sidebar-accent");
    expect(screen.getByRole("link", { name: "Settings" })).not.toHaveAttribute("data-status", "active");
    // "/" matches only itself, so Today is not current on /accounts.
    expect(screen.getByRole("link", { name: /Today/u })).not.toHaveAttribute("data-status", "active");
  });

  it("shows a count badge only on items that have one, with text for screen readers", async () => {
    await renderInRouter(<Sidebar items={NAV} />, { routes: ROUTES });
    expect(screen.getByRole("link", { name: /Today.*3 need attention/u })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Accounts" })).toBeInTheDocument();
  });

  it("collapses to an icon rail that keeps the item names for screen readers", async () => {
    const user = userEvent.setup();
    await renderInRouter(<Sidebar items={NAV} />, { routes: ROUTES });
    expect(screen.getByText("Accounts")).not.toHaveClass("sr-only");

    await user.click(screen.getByRole("button", { name: "Collapse sidebar" }));

    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Collapse sidebar" })).toBeNull();
    expect(screen.getByText("Accounts")).toHaveClass("sr-only");
    expect(screen.getByRole("link", { name: "Accounts" })).toBeInTheDocument();
  });
});

describe("BottomTabs", () => {
  it("renders one tab per item and marks the current page", async () => {
    await renderInRouter(<BottomTabs items={NAV} />, { routes: ROUTES, at: "/settings" });
    const tabs = screen.getByRole("navigation", { name: "Main tabs" });
    expect(within(tabs).getAllByRole("link")).toHaveLength(NAV.length);
    expect(within(tabs).getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
    expect(within(tabs).getByRole("link", { name: "Settings" })).toHaveAttribute("data-status", "active");
    expect(within(tabs).getByRole("link", { name: "Accounts" })).not.toHaveAttribute("data-status", "active");
  });
});

describe("PageHeader", () => {
  it("shows the page title as the level-one heading with its actions", () => {
    render(<PageHeader title="Accounts" actions={<button type="button">Add an account</button>} />);
    expect(screen.getByRole("heading", { level: 1, name: "Accounts" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Add an account" })).toBeVisible();
  });
});
