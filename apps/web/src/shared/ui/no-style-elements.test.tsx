import { act, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "./primitives/dialog";
import { Toaster, toast } from "./primitives/toaster";

// SR-24 and ADR 0001: the production CSP has no `style-src` and no nonce, so the browser blocks
// every `<style>` element that a script adds. Two libraries add one by default: sonner (at import)
// and react-style-singleton (through react-remove-scroll, when a modal opens). Both are patched
// with `pnpm patch` (see `patchedDependencies` in pnpm-workspace.yaml). These tests fail if a
// patch is lost, for example after a version bump that drops the patched version.

function styleElements() {
  return document.querySelectorAll("style");
}

describe("runtime style injection (SR-24)", () => {
  it("adds no <style> element when the UI layer is imported", () => {
    expect(styleElements()).toHaveLength(0);
  });

  it("adds no <style> element when a toast shows", async () => {
    render(<Toaster />);
    act(() => {
      toast("Saved");
    });

    expect(await screen.findByText("Saved")).toBeInTheDocument();
    expect(styleElements()).toHaveLength(0);
  });

  it("locks scroll for a modal dialog with an adopted stylesheet, not a <style> element", () => {
    const view = render(
      <Dialog open>
        <DialogContent>
          <DialogTitle>Sign out everywhere</DialogTitle>
          <DialogDescription>This ends every session except this one.</DialogDescription>
        </DialogContent>
      </Dialog>,
    );

    expect(styleElements()).toHaveLength(0);
    expect(document.adoptedStyleSheets).toHaveLength(1);
    const rules = Array.from(document.adoptedStyleSheets[0]?.cssRules ?? [], (rule) => rule.cssText).join("\n");
    expect(rules).toContain("data-scroll-locked");
    expect(rules).toContain("overflow: hidden");

    // The sheet goes away with the last modal, as the <style> element did.
    view.unmount();
    expect(document.adoptedStyleSheets).toHaveLength(0);
  });
});
