import { describe, expect, it } from "vitest";
import * as ui from "./index";

// DS-19: features import UI only from this index, so everything a feature needs is exported here.
const PUBLIC_NAMES = [
  "Alert",
  "AppShell",
  "BottomTabs",
  "Button",
  "Dialog",
  "DialogContent",
  "DialogDescription",
  "DialogFooter",
  "DialogHeader",
  "DialogTitle",
  "EmptyState",
  "ErrorState",
  "FormField",
  "Icon",
  "Input",
  "Label",
  "PageHeader",
  "Sidebar",
  "STATUS_ICONS",
  "StatusBadge",
  "Toaster",
  "cn",
  "toast",
];

describe("shared/ui public index", () => {
  it.each(PUBLIC_NAMES)("exports %s", (name) => {
    expect(ui).toHaveProperty(name);
    expect((ui as Record<string, unknown>)[name]).toBeDefined();
  });
});
