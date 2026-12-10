import { describe, expect, it, vi } from "vitest";
import { registerStoreReset, resetAllStores } from "./reset";

describe("store reset registry", () => {
  it("runs every registered reset", () => {
    const first = vi.fn();
    const second = vi.fn();
    registerStoreReset(first);
    registerStoreReset(second);

    resetAllStores();

    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("runs the other resets when one throws", () => {
    // A registered reset stays registered, so this one stops failing when the test is over.
    let broken = true;
    const after = vi.fn();
    registerStoreReset(() => {
      if (broken) {
        throw new Error("broken reset");
      }
    });
    registerStoreReset(after);

    try {
      expect(() => {
        resetAllStores();
      }).toThrow(AggregateError);
      expect(after).toHaveBeenCalledTimes(1);
    } finally {
      broken = false;
    }
  });
});
