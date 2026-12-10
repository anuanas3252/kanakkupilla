import { QueryClientProvider } from "@tanstack/react-query";
import { type ReactNode, useLayoutEffect } from "react";
import { listenForSignOut } from "@/shared/session/signOut";
import { Toaster } from "@/shared/ui";
import { queryClient, setSessionExpiredHandler } from "./queryClient";
import { endSession, expireSession } from "./sessionEnd";

export function Providers({ children }: { children: ReactNode }) {
  // The layout effect runs in the commit, before any response can arrive, so the first 401 of
  // the first route load finds the handler.
  useLayoutEffect(() => {
    setSessionExpiredHandler(expireSession);
    const stopListening = listenForSignOut(endSession);
    return () => {
      setSessionExpiredHandler(null);
      stopListening();
    };
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      {children}
      {/* The one Toaster of the app. Pages raise toasts with `toast`, and never mount their own. */}
      <Toaster />
    </QueryClientProvider>
  );
}
