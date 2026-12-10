// Calls every function, even when one of them throws, then throws the errors together. A cleanup
// step that fails must not stop the steps after it (sign-out must always finish).
export function callAll(fns: Iterable<() => void>): void {
  const errors: unknown[] = [];
  for (const fn of fns) {
    try {
      fn();
    } catch (error) {
      errors.push(error);
    }
  }
  if (errors.length > 0) {
    throw new AggregateError(errors, "At least one callback failed.");
  }
}
