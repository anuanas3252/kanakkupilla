import { z } from "zod";

// SR-24: the CSP has no 'unsafe-eval'. Zod 4 probes for eval with `new Function("")` when it builds
// an object schema, and Chromium reports that probe as a CSP violation even though zod catches the
// error. jitless skips the probe and the compiled parsers; the results of parsing do not change.
// Zod reads the setting when a schema is built, so main.tsx imports this module before any other.
z.config({ jitless: true });
