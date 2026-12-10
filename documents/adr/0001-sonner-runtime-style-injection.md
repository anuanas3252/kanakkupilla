# ADR 0001: Keep the CSP strict by patching libraries that inject a `<style>` element

| **Item** | **Value**                                          |
|----------|----------------------------------------------------|
| Status   | Accepted                                           |
| Date     | 10 December 2026                                   |
| Decided  | The owner, on 10 December 2026 (AD-34)             |
| Rules    | SR-24 (strict CSP), SR-29 (dependencies), DS-19    |

## Context

Caddy sends a Content-Security-Policy with no `style-src` (ARCHITECTURE 11.7). The browser then uses `default-src 'self'`. That blocks every `<style>` element that a script adds, and every `style="..."` attribute that is parsed from markup or set with `setAttribute`. Two things are not blocked: a property set through the CSSOM (`el.style.x = ...`) and a constructable stylesheet in `document.adoptedStyleSheets`.

sonner (the toast library, DESIGN 9.1) writes its CSS into a new `<style>` element when its module loads (`__insertCSS`). With the strict CSP, toasts would show without any style.

An audit of the production bundle found a second injector, `react-style-singleton`. `react-remove-scroll` uses it, and Radix uses `react-remove-scroll` to lock the page scroll while a modal is open. It adds a `<style>` element each time the first modal opens.

| Injector | Package and version | What triggers it | Blocked by the CSP |
|----------|---------------------|------------------|--------------------|
| `__insertCSS` | sonner 2.0.8 | Importing sonner, so every page that has the `Toaster` | Yes. Toasts have no layout, colour or animation |
| `createElement("style")` in `makeStyleTag` | react-style-singleton 2.2.3, through react-remove-scroll and `@radix-ui/react-dialog` | Opening a modal `Dialog`. Radix Select, DropdownMenu, AlertDialog and a modal Popover use the same code, so they would trigger it too | Yes. The page behind the modal can scroll, and the scroll bar width is not kept |
| `createElement("style")` in react-dom | react-dom 19.3.1 | Only a rendered `<style href precedence>` element. The app renders none | Yes, but the code never runs. It is in every React 19 bundle |

Nothing else in the bundle creates a `<style>` element or sets a `style` attribute with `setAttribute`. The `index.html` that Vite writes has a script tag and a stylesheet link only.

## Decision

Keep `style-src` strict. Do not add `'unsafe-inline'` and do not add a nonce. Do not change the CSP.

1. Patch sonner with `pnpm patch` (`patches/sonner@2.0.8.patch`). The patch removes `__insertCSS` and its call from `dist/index.mjs` and `dist/index.js`. `shared/ui/primitives/toaster.tsx` imports `sonner/dist/styles.css` as a normal stylesheet, so Vite puts sonner's rules in the built CSS file. The `exports` map of sonner allows that import.
2. Patch react-style-singleton with `pnpm patch` (`patches/react-style-singleton@2.2.3.patch`). The patch changes `stylesheetSingleton` in the `es5`, `es2015` and `es2019` builds. It builds a constructable stylesheet (`new CSSStyleSheet()`, `replaceSync`) and adds it to `document.adoptedStyleSheets`. It removes the sheet when the last user goes away, as the original removed the `<style>` element. A browser without constructable stylesheets gets no sheet and no `<style>` element.
3. Add `make check-style-injection` (`infra/scripts/check_style_injection.py`). It builds the production bundle and fails if the bundle can add a `<style>` element, unless the hit is on its explicit allowlist. Today the allowlist has one entry, the react-dom code that never runs. Each entry has the exact number of places that the audit found (one here), anchored on react-dom's own neighbouring code. The check fails when a bundle has more places (a new injector may hide behind the entry) or fewer (the entry is stale, so audit again). The target runs in `make ci` and in the CI `e2e` job, right after `check-design-bundle`. It also fails if sonner is in the bundle and its rules are not in the built CSS.
4. Task 32 (end-to-end tests) listens for `securitypolicyviolation` events on the production bundle behind Caddy, with a toast and a modal dialog on screen. It must see none. This is the runtime proof, and it also checks that Chromium does not block the adopted stylesheet.

## Options considered

| Option | Why not |
|--------|---------|
| `style-src 'unsafe-inline'` | It is the weakest choice. It lets any injected markup restyle the page, and so weakens SR-24 for the sake of two libraries. |
| A nonce on the `<style>` element | The page is a static file that Caddy serves. A nonce must be new for each response, so Caddy would have to template `index.html`. The libraries would also need to read the nonce (`__webpack_nonce__`). That is more moving parts in the security header than a patch. |
| A hash in `style-src` | sonner's CSS is stable, so a hash would work for sonner. The scroll-lock CSS holds a measured scroll bar width, so its hash changes. It also still needs a CSP change. |
| Our own toast component, and our own modal | It removes the patch, but it costs a lot of work for an accessible live region, stacking, swipe, and focus trap and scroll lock for a modal. DESIGN 9.1 chose sonner and Radix to avoid that work. |
| `modal={false}` on Radix dialogs | It removes the scroll lock, but it also removes the focus trap and the inert background that make a dialog accessible. |
| Patch the libraries (chosen) | Small patches, in files that the lockfile pins by hash. The CSP stays unchanged. The check and the runtime test catch a lost patch. |
| Second injector: static CSS plus a no-op patch | A fallback for react-style-singleton. It is needed only if a browser blocks adopted stylesheets. Not used, because the constructable stylesheet keeps the same behaviour in about 30 lines per build. |
| Second injector: accept the degradation | A fallback that the controller allowed. Not used, because the first option works. |

## Consequences

- We maintain two patches. Each patch is tied to one exact version (`patchedDependencies` in `pnpm-workspace.yaml`, with the patch hash in `pnpm-lock.yaml`). After a version bump, redo the patch (`pnpm patch <name>@<version>`, then `pnpm patch-commit`) and read the upstream release notes first: upstream may have fixed the injection.
- The `caddy-web` image build copies `patches/` before `pnpm install`, because `pnpm-workspace.yaml` lists the patch files and the install fails without them (`ERR_PNPM_PATCH_NOT_FOUND`). `backend/tests/tooling/test_docker_context.py` pins the `COPY` line and `.dockerignore`.
- `check-style-injection` and the unit test `apps/web/src/shared/ui/no-style-elements.test.tsx` fail if a patch is lost. The Task 32 CSP test fails if the browser blocks anything.
- A new library that injects a `<style>` element turns the check red. It then needs a patch, a replacement, or a new reviewed allowlist entry with a reason. The check finds `createElement("style")`, `createElementNS(ns, "style")`, `jsx("style", ...)` (for example, Radix ScrollArea, which is not installed), `<style` in a script, `__insertCSS`, and `setAttribute("style")`. It cannot see a library that imports `createElement` under another name. The Task 32 test is the second line of defence for that case.
- Known limitation: a browser without constructable stylesheets (Safari before 16.4, Firefox before 101) does not lock the page scroll behind a modal. The dialog still traps focus and hides the background from screen readers. The app targets current browsers, so this is accepted.
- `sonner/dist/styles.css` holds the same rules as the CSS string that the patch removed. The shipped file is the unminified source. Compared without whitespace, they differ only in quoting, selector order and number forms (`.4s` and `400ms`). Compare them again when sonner is upgraded.
