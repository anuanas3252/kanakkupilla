import { describe, expect, it, vi } from "vitest";
import { callAll } from "./callAll";

describe("callAll", () => {
  it("calls every function in order", () => {
    const calls: number[] = [];

    callAll([() => calls.push(1), () => calls.push(2), () => calls.push(3)]);

    expect(calls).toEqual([1, 2, 3]);
  });

  it("calls the rest when one throws, then throws every error together", () => {
    const first = new Error("first");
    const second = new Error("second");
    const last = vi.fn();

    let thrown: unknown;
    try {
      callAll([
        () => {
          throw first;
        },
        () => {
          throw second;
        },
        last,
      ]);
    } catch (error) {
      thrown = error;
    }

    expect(thrown).toBeInstanceOf(AggregateError);
    expect((thrown as AggregateError).errors).toEqual([first, second]);
    expect(last).toHaveBeenCalledTimes(1);
  });

  it("returns when there is nothing to call", () => {
    expect(() => {
      callAll([]);
    }).not.toThrow();
  });
});
