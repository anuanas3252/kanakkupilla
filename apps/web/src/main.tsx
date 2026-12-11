// First: zod must be jitless before any module builds a schema (SR-24, see zodConfig.ts).
import "./shared/lib/zodConfig";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./app/App";
import { configureApiClient } from "./shared/api/client";
import { useSessionStore } from "./shared/stores/session";

const container = document.getElementById("root");
if (container === null) {
  throw new Error("index.html has no #root element.");
}

// The API client reads the CSRF token from the in-memory session store for each unsafe request.
configureApiClient({ getCsrfToken: () => useSessionStore.getState().csrfToken });

createRoot(container).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
