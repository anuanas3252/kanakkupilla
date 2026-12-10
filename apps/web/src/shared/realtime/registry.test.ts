import { describe, expect, it, vi } from "vitest";
import { closeAllStreams, registerStream } from "./registry";

describe("stream registry", () => {
  it("closes every registered stream once", () => {
    const first = vi.fn();
    const second = vi.fn();
    registerStream(first);
    registerStream(second);

    closeAllStreams();
    closeAllStreams();

    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);
  });

  it("does not close a stream that was unregistered", () => {
    const close = vi.fn();
    const unregister = registerStream(close);

    unregister();
    closeAllStreams();

    expect(close).not.toHaveBeenCalled();
  });

  it("closes the other streams when one throws to close, and forgets them all", () => {
    const other = vi.fn();
    registerStream(() => {
      throw new Error("broken stream");
    });
    registerStream(other);

    expect(() => {
      closeAllStreams();
    }).toThrow(AggregateError);
    expect(other).toHaveBeenCalledTimes(1);

    closeAllStreams();
    expect(other).toHaveBeenCalledTimes(1);
  });
});
