import { useCallback, useRef } from "react";

// Runs a task unless the last one is still running. A second click or a second Enter then sends no
// second request. The check reads a ref, not render state, so it holds even before the button has
// been drawn disabled.
export function useSingleFlight(): (task: () => Promise<void>) => Promise<void> {
  const busy = useRef(false);
  return useCallback(async (task) => {
    if (busy.current) {
      return;
    }
    busy.current = true;
    try {
      await task();
    } finally {
      busy.current = false;
    }
  }, []);
}
