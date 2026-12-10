import { create } from "zustand";
import { registerStoreReset } from "./reset";

interface SessionState {
  // The session cookie is HttpOnly, so the page never reads it. The CSRF token comes from the
  // sign-in or session response body. It lives here, in memory only. Nothing writes it to Web
  // Storage, IndexedDB, a cookie or a URL (SR-22, SR-23, FRE-06).
  csrfToken: string | null;
  setCsrfToken: (token: string | null) => void;
}

export const useSessionStore = create<SessionState>()((set) => ({
  csrfToken: null,
  setCsrfToken: (csrfToken) => {
    set({ csrfToken });
  },
}));

registerStoreReset(() => {
  useSessionStore.setState({ csrfToken: null });
});
