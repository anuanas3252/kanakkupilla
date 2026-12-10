import { RouterProvider } from "@tanstack/react-router";
import "@/shared/ui/theme.css";
import { Providers } from "./providers";
import { router } from "./router";

export function App() {
  return (
    <Providers>
      <RouterProvider router={router} />
    </Providers>
  );
}
