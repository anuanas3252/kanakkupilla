import { callAll } from "@/shared/lib/callAll";

// Every Zustand store registers a reset here, so sign-out can return all of them to their
// starting state. Stores hold UI and real-time state only, and they live in memory (FRE-02).
const resets = new Set<() => void>();

export function registerStoreReset(reset: () => void): void {
  resets.add(reset);
}

export function resetAllStores(): void {
  callAll(resets);
}
