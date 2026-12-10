# Kanakkupilla Design System

| **Item**   | **Value**                                                                                   |
|------------|---------------------------------------------------------------------------------------------|
| Status     | Approved by the owner                                                                       |
| Version    | 1.1                                                                                         |
| Date       | 10 December 2026                                                                            |
| Based on   | [PRD.md](PRD.md) 0.7, [ARCHITECTURE.md](ARCHITECTURE.md) 1.0, [SECURITY.md](SECURITY.md) 1.0 |
| Reference  | [image.png](image.png): the owner's mood reference. It sets the look, not the screens.      |
| Preview    | [design-artifact/Kanakkupilla/index.html](design-artifact/Kanakkupilla/index.html): every card, rendered (Section 4) |

This document defines how the web app looks and behaves. Read it before you build or change any UI. It gives:

- the principles and the design rules (`DS-xx`), which reviews cite
- the libraries and where the design code lives
- the tokens: colour, type, space, shape and motion
- the layout, the components and the chart rules
- the accessibility, copy and enforcement rules
- the computed contrast values that prove the tokens pass

The app is **dark only**. There is no light theme and no theme switch.

## 1. Principles

1. **Dark only.** One theme, tuned for a dark room and an OLED phone.
2. **Monochrome plus one ember.** Almost everything is white or grey. Ember orange (`#FF5A1F`) appears only where you must look.
3. **Orange means "look here"** (owner decision). Ember marks:
   - over budget, overdue, and due today
   - a failed import, job, backup or sign-in check
   - a stale or missing exchange rate, and an incomplete total
   - a fall that matters, such as net worth down
   - the focus series of a comparison chart
   - a live microphone
   - the confirm button of a destructive action
4. **Good news is calm.** Gains, income and "on track" use primary text with **+**, **↑** or a check icon. There is no green.
5. **Never colour alone** (UX-04). Every state has an icon and a text label as well.
6. **Numbers lead.** Key figures are large and light, not bold. Each view has one hero figure.
7. **Overview screens show, work screens work.** The Dashboard and Today screens use the card look from the reference. Tables, imports, loan schedules and forms use a quieter, flat, dense style.
8. **Honest numbers.**
   - Freshness, incomplete totals and the FX basis are always visible (PRD 12.2, DSH-06).
   - Money values never animate.
   - Nothing financial updates before the server confirms it (FRE-07).

## 2. Design Rules

IDs are permanent. Do not renumber them.

| **ID** | **Rule**                                                                                                                                       | **Checked by**                       |
|--------|------------------------------------------------------------------------------------------------------------------------------------------------|--------------------------------------|
| DS-01  | Dark only. No light tokens, no `dark:` variants, no `prefers-color-scheme` branches.                                                           | Red-flag search                      |
| DS-02  | Colour values live only in `theme.css`. Components use token classes. No raw hex, `rgb()`, `hsl()`, `oklch()` or arbitrary colour classes elsewhere. | CI search (Section 16)               |
| DS-03  | Ember marks only what Section 5.2 lists. Never use it for decoration, links, selection, focus or branding.                                     | Review                               |
| DS-04  | Every status shows an icon and a text label as well as its colour.                                                                             | Component tests, review              |
| DS-05  | Text meets 4.5:1, or 3:1 at 24 px and above. Control borders and meaningful chart marks meet 3:1.                                              | Token contrast test                  |
| DS-06  | Filled ember always carries `on-ember` text (`#0A0A0B`). White text on ember fails contrast.                                                   | Token contrast test                  |
| DS-07  | Focus is always visible: a 2 px light ring with a 2 px offset. Never remove it. Never colour it ember.                                         | Playwright, review                   |
| DS-08  | One hero figure per view.                                                                                                                      | Review                               |
| DS-09  | Money renders only through `MoneyAmount` or the `shared/money` formatter. Tabular figures appear only in table columns and chart axes.         | Red-flag search                      |
| DS-10  | A converted amount appears with its original amount and FX basis (PRD 12.2, DSH-06).                                                           | Component test                       |
| DS-11  | Every chart has an accessible name, a one-sentence text summary and a table view (UX-04).                                                      | Component test, axe-core             |
| DS-12  | A chart codes at most two series by colour, from the allowed pairs in Section 10.2. More series go to small multiples or ranked bars.          | Review                               |
| DS-13  | No pie, donut, dual-axis, 3D, candlestick or gradient-text charts.                                                                             | Review                               |
| DS-14  | Motion respects `prefers-reduced-motion`. Money values never animate: no count-up and no tweening.                                             | Playwright reduced-motion run        |
| DS-15  | Glass (backdrop blur) appears only on small overlays and pills, with a solid fallback. Never on tables or scrolling lists.                      | Review                               |
| DS-16  | Targets are at least 24 × 24 px, and at least 44 × 44 px on a coarse pointer.                                                                  | Playwright                           |
| DS-17  | Untrusted text renders as text (SR-22). AI answers use a Markdown renderer with raw HTML off.                                                  | Red-flag search                      |
| DS-18  | Fonts, icons and images are bundled. No CDN or third-party origin (SR-24).                                                                     | CSP header test                      |
| DS-19  | Features import UI only from the `shared/ui` public index. Only `shared/ui` imports Radix, Recharts and the other UI libraries directly.        | ESLint import rules                  |
| DS-20  | A new component or variant appears on the style guide route with a visual snapshot.                                                            | Review, Playwright                   |
| DS-21  | Digit grouping follows the amount's currency. INR uses Indian grouping (12,34,567.00 INR). Every other currency uses Western grouping (1,234,567.00 AED). Only `shared/money` chooses it. | Money format test, red-flag search |

## 3. Libraries

ARCHITECTURE 10.1 already chose shadcn/ui on Radix with Tailwind CSS. The rest are my calls.

| **Concern**               | **Choice**                                                | **Why**                                                                                     |
|---------------------------|-----------------------------------------------------------|---------------------------------------------------------------------------------------------|
| Styling and tokens        | Tailwind CSS v4, tokens in `@theme`                       | Compiles to static CSS. No runtime styling cost. Works with the strict CSP (SR-24).          |
| Components                | shadcn/ui on Radix primitives                             | The code is copied into the repo, so we own and restyle it. Radix gives keyboard, focus and ARIA behaviour. |
| Variants                  | class-variance-authority, tailwind-merge, clsx            | The shadcn standard. One `cn()` helper.                                                     |
| Charts                    | shadcn Chart on Recharts 3                                | Themed by CSS variables. Its accessibility layer gives keyboard movement between points.    |
| Tables                    | TanStack Table and TanStack Virtual                       | Headless, so it takes our styles. Virtual rows keep years of transactions fast.             |
| Icons                     | lucide-react                                              | Tree-shaken. Thin strokes match the reference.                                              |
| Font                      | Inter Variable through `@fontsource-variable/inter`       | Self-hosted (SR-24). Clear figures at small sizes.                                          |
| Enter and exit animation  | tw-animate-css                                            | CSS only. The shadcn default for Tailwind v4.                                               |
| Toasts                    | sonner (shadcn Sonner)                                    | Announces through a live region.                                                            |
| Command palette, combobox | cmdk (shadcn Command)                                     | Fast keyboard search for accounts, payees and pages.                                        |
| Dates                     | react-day-picker (shadcn Calendar)                        | Range selection with presets.                                                               |
| Mobile sheets             | vaul (shadcn Drawer)                                      | Native-feeling bottom sheets for capture and filters.                                       |

**Not chosen:**

- **MUI, Chakra, Mantine, Ant Design.** They bring their own design language to fight, more weight and, for some, runtime styling.
- **Tremor, Nivo, ECharts.** A second chart look. ECharts renders to canvas, which is weaker for screen readers.
- **Storybook.** A dev-only style guide route (Section 16) covers the same need with less tooling. We can add Storybook later without changing components.

## 4. Where It Lives

```
apps/web/src/shared/ui/
  theme.css      # all tokens; the only file with colour values (DS-02)
  primitives/    # shadcn/ui components, copied in and owned: button, dialog, input, ...
  charts/        # ChartCard, chart presets (axis, grid, tooltip, legend), hatch pattern
  finance/       # MoneyAmount, HeroFigure, StatTile, DeltaChip, FreshnessChip, DraftPreview, ...
  status/        # StatusBadge, AttentionItem, JobStateChip, EmptyState, ErrorState
  layout/        # AppShell, Sidebar, BottomTabs, PageHeader, BentoGrid, FilterBar
  motifs/        # DotMotif, Watermark
  icons.ts       # Icon wrapper and the fixed status icon map
  index.ts       # public surface; features import only from here (DS-19)
apps/web/src/routes/_design/   # dev-only style guide (Section 16)
```

- `components.json` points shadcn's generator at `shared/ui/primitives`.
- `finance/` components use `shared/money` for formatting. They never format money themselves (DS-09).
- `theme.css` is imported once, in `app/`.

**The static preview.** [design-artifact/Kanakkupilla/index.html](design-artifact/Kanakkupilla/index.html) shows every token, component and both screen sketches, with sample data. Open it in a browser. It needs no server. It is the visual reference until the `/_design` route exists.

- When the preview and this document disagree, this document wins.
- Its `components/bundle.css` and `.kp-*` classes exist only to draw the preview. Never copy them into `apps/web`. Build components with Tailwind and `theme.css` (Section 15).
- After you change a card, rebuild the page with `python3 -I documents/design-artifact/build_index.py`.

## 5. Colour

### 5.1 Tokens

Contrast is against `card` (`#141416`), the most common surface. Section 17 gives the full table.

**Surfaces**

| **Token**    | **Value** | **Use**                                                    |
|--------------|-----------|------------------------------------------------------------|
| `background` | `#0A0A0B` | Page                                                       |
| `card`       | `#141416` | Cards, flat panels, table containers (surface 1)           |
| `popover`    | `#1C1C1F` | Menus, popovers, tooltips, inputs, hovered rows (surface 2) |
| `surface-3`  | `#242428` | Selected rows, pressed states, neutral badges (surface 3)  |

**Text**

| **Token**           | **Value** | **Contrast on card** | **Use**                                              |
|---------------------|-----------|----------------------|------------------------------------------------------|
| `foreground`        | `#F2F2F3` | 16.45                | Body text, figures, headings                         |
| `muted-foreground`  | `#A1A1A8` | 7.17                 | Secondary text, inactive navigation                  |
| `subtle-foreground` | `#8E8E95` | 5.65                 | Captions, axis ticks, table headers, placeholders    |

**Lines**

| **Token**       | **Value**                  | **Use**                                                       |
|-----------------|----------------------------|---------------------------------------------------------------|
| `border`        | white at 8%                | Card and divider lines. Decorative only.                      |
| `border-strong` | white at 14%               | Overlay edges, totals rows. Decorative only.                  |
| `input`         | `#75757D`                  | Borders that identify a control: input, checkbox, radio. 4.03 on card, 3.39 on surface 3. |
| `ring`          | `#F2F2F3`                  | Focus ring                                                    |

**Neutral actions**

| **Token**            | **Value** | **Use**                                     |
|----------------------|-----------|---------------------------------------------|
| `primary`            | `#F2F2F3` | Primary button fill                         |
| `primary-hover`      | `#FFFFFF` | Primary button hover                        |
| `primary-pressed`    | `#D9D9DC` | Primary button pressed                      |
| `primary-foreground` | `#0A0A0B` | Text on primary (17.69, 19.79 hover, 14.05 pressed) |

**Ember**

| **Token**       | **Value**              | **Use**                                                         |
|-----------------|------------------------|-----------------------------------------------------------------|
| `ember`         | `#FF5A1F`              | Attention text and icons (5.90 on card), focus series, filled critical badges |
| `ember-hover`   | `#FF7A47`              | Hover on filled ember (7.66 with `on-ember`)                    |
| `ember-pressed` | `#E04A12`              | Pressed filled ember (4.86 with `on-ember`)                     |
| `on-ember`      | `#0A0A0B`              | Text and icons on filled ember (6.35). Never white (3.12, fails). |
| `ember-wash`    | ember at 12%           | Background of attention badges and rows                         |

**Charts**

| **Token**     | **Value** | **Use**                                                             |
|---------------|-----------|---------------------------------------------------------------------|
| `chart-1`     | `#FF5A1F` | Focus series (ember)                                                |
| `chart-2`     | `#C3C3C8` | A single series, or the first of two neutral series                 |
| `chart-3`     | `#9A9AA0` | Context series next to the focus series                             |
| `chart-4`     | `#6E6E75` | Planned or expected series (dashed), or the second neutral series   |
| `chart-grid`  | `#26262A` | Horizontal gridlines                                                |
| `chart-axis`  | `#3A3A40` | Zero line, crosshair                                                |
| `ramp-1` to `ramp-7` | `#26262A`, `#3D3D42`, `#58585E`, `#77777E`, `#9B9BA1`, `#C3C3C8`, `#ECECEE` | Heatmaps and other magnitude scales. Lightness rises steadily. |

**Material**

| **Token**                   | **Value**                 | **Use**                         |
|-----------------------------|---------------------------|---------------------------------|
| `card-top`, `card-bottom`   | `#1A1A1D`, `#121214`      | Card gradient (Section 7.4)     |
| `card-highlight`            | white at 6%               | Inset top highlight on cards    |
| `glass`, `glass-border`     | white at 6%, white at 10% | Glass pills and chart overlays  |
| `scrim`                     | black at 60%              | Behind dialogs and sheets       |

shadcn's own `accent` variable is its **hover surface**, not our orange. It maps to `surface-3`. Our orange is always called `ember` in code.

### 5.2 What gets ember

| **Situation**                                   | **Treatment**                                     |
|-------------------------------------------------|---------------------------------------------------|
| Over budget, due today, needs review            | Attention: ember text and icon on `ember-wash`    |
| Overdue, failed job or import, backup failed    | Critical: filled ember with `on-ember` text       |
| Stale rate (borrowed, AD-25)                    | Attention chip: "Rate from 3 Dec"                 |
| Missing rate, incomplete total                  | Critical badge: "Incomplete"                      |
| A fall that matters (net worth down, savings behind) | Attention `DeltaChip`                        |
| Focus series of a comparison chart              | `chart-1`                                         |
| Live microphone                                 | Ember dot with the label "Listening"              |
| Confirm button of a destructive action          | Filled ember, inside the confirm dialog only      |
| Form field error                                | Ember border, ember icon and ember message text   |

Everything else stays neutral, including:

- links, selection and focus
- navigation and the active page
- primary buttons, which are light grey
- income, gains and success messages

### 5.3 Status

| **Status** | **Colour**                          | **Icon (lucide)**     | **Example label**          |
|------------|-------------------------------------|-----------------------|----------------------------|
| Critical   | Filled `ember`, `on-ember` text     | `OctagonAlert`        | "Overdue", "Import failed" |
| Attention  | `ember` text on `ember-wash`        | `TriangleAlert`       | "Over by AED 120"          |
| Positive   | `foreground` text on `surface-3`    | `CircleCheck`         | "On track", "Reconciled"   |
| Info       | `muted-foreground` on `surface-3`   | `Info`                | "Draft", "Queued"          |
| Pending    | `muted-foreground` on `surface-3`   | `LoaderCircle` (static under reduced motion) | "Processing" |
| Stale      | `ember` text on `ember-wash`        | `Clock`               | "Rate from 3 Dec"          |
| Incomplete | Filled `ember`, `on-ember` text     | `CircleDashed`        | "Incomplete"               |

## 6. Typography

The font is Inter Variable, self-hosted. The minimum size is 12 px.

| **Token** | **Size / line** | **Weight** | **Tracking** | **Use**                                          |
|-----------|-----------------|------------|--------------|--------------------------------------------------|
| `hero`    | 48 / 52 px      | 300        | −0.02 em     | The one key figure per view. 40 / 44 px on phones. |
| `figure`  | 32 / 36 px      | 400        | −0.015 em    | Stat tile values                                 |
| `title`   | 20 / 28 px      | 500        | 0            | Page titles                                      |
| `heading` | 16 / 24 px      | 500        | 0            | Card and section titles                          |
| `body`    | 14 / 20 px      | 400        | 0            | Default text, table cells                        |
| `label`   | 13 / 18 px      | 500        | 0            | Form labels, buttons, navigation                 |
| `caption` | 12 / 16 px      | 400        | 0            | Axis ticks, table headers, helper text, timestamps |

- **Figures.** Proportional by default. Use `tabular-nums` only in table numeric columns and chart axes, where digits must line up.
- **Currency code.** Smaller than the number, in `muted-foreground`, as in the reference ("6,61 $"). `MoneyAmount` styles it (Section 9.2).
- **Prose width.** Help text and AI answers stop at 72 characters per line.
- **Case.** Sentence case everywhere, including buttons and table headers. No all-caps labels.
- **No gradient text.** Its contrast cannot be guaranteed.

## 7. Space, Shape and Elevation

### 7.1 Spacing

The base unit is 4 px, using Tailwind's default scale.

| **Context**                    | **Value**                     |
|--------------------------------|-------------------------------|
| Card padding                   | 20 px, 16 px on phones        |
| Gap between cards              | 16 px, 12 px on phones        |
| Gap inside a card              | 12 px between blocks, 4–8 px within a block |
| Table cell                     | 12 px horizontal              |
| Page padding                   | 32 px desktop, 24 px tablet, 16 px phone |

### 7.2 Radius

| **Token**     | **Value** | **Use**                                      |
|---------------|-----------|----------------------------------------------|
| `rounded-sm`  | 8 px      | Checkboxes, small chips                      |
| `rounded-md`  | 10 px     | Inputs, tooltips, menus                      |
| `rounded-lg`  | 12 px     | Table containers, flat panels                |
| `rounded-xl`  | 16 px     | Cards                                        |
| `rounded-2xl` | 20 px     | Hero cards, dialogs, sheets                  |
| `rounded-full`| pill      | Buttons, badges, segmented controls, glass pills |

### 7.3 Elevation

| **Level** | **Used by**                      | **Treatment**                                                        |
|-----------|----------------------------------|----------------------------------------------------------------------|
| 0         | Page                             | `background`                                                         |
| 1         | Cards, panels                    | Surface and border. Cards add the inset highlight. No drop shadow.   |
| 2         | Menus, popovers, tooltips        | `popover`, `border-strong`, shadow `0 8px 24px` black at 50%         |
| 3         | Dialogs, sheets                  | `popover`, `border-strong`, shadow `0 24px 64px` black at 60%, `scrim` behind |

### 7.4 Materials

- **Card** (`surface-card`). A vertical gradient from `card-top` to `card-bottom`, a 1 px `border` and an inset 1 px top highlight. Radius 16 px. Use it on overview screens only.
- **Flat panel** (`surface-flat`). Solid `card`, a 1 px `border`, radius 12 px. Use it on work screens.
- **Glass pill** (`surface-glass`). `glass` fill, `glass-border` and a 12 px backdrop blur.
  - Use it only for small overlays, such as the action pill over a chart in the reference.
  - Under `prefers-reduced-transparency`, or where blur is unsupported, it falls back to solid `popover` (DS-15).

## 8. Layout

### 8.1 App shell

| **Width**          | **Navigation**                                       | **Content**                     |
|--------------------|------------------------------------------------------|---------------------------------|
| 1024 px and up     | Sidebar, 240 px, collapsible to a 72 px icon rail    | Max 1440 px, 32 px padding      |
| 768–1023 px        | 72 px icon rail                                      | 24 px padding                   |
| Below 768 px       | Top bar, plus a bottom tab bar                        | 16 px padding, no horizontal scroll (UX-01) |

**Sidebar groups**, from PRD 12.1:

- **Today** and **Dashboard**
- **Money:** accounts, transactions, imports
- **Planning:** budgets, subscriptions, savings goals, cash flow
- **Debt and transfers:** loans, remittances
- **Assistant** and **Documents**
- **Settings**, at the bottom

The active item uses `card` fill with `foreground` text. Inactive items use `muted-foreground`. A count badge shows only for items that need attention.

**Bottom tabs on phones:** Today, Transactions, Add, Assistant and More. Add opens the capture sheet.

### 8.2 Density

| **Mode**  | **Screens**                                               | **Style**                                                      |
|-----------|-----------------------------------------------------------|----------------------------------------------------------------|
| Overview  | Dashboard, Today                                          | Bento grid of `surface-card` cards, hero figure, motifs allowed |
| Work      | Transactions, imports, accounts, loans, schedules, budgets, reports, forms, settings | `surface-flat` panels, dense tables, no motifs or watermarks |

The bento grid has 12 columns from 1280 px, 6 columns from 768 px and 1 column below. Cards span 3, 4, 6, 8 or 12 columns.

### 8.3 Dashboard sketch

```
┌───────────┬────────────────────────────────────────────────────────────────────┐
│ Today     │ Dashboard       [This month v] [All accounts v] [AED v]            │
│ Dashboard │                                                                    │
│           │ +------------------------------+ +-------------+ +-------------+   │
│ Money     │ | ooo Net worth                | | Assets      | | Liabilities |   │
│  Accounts │ | 412,380 AED     <- hero 48px | | 520,100 AED | | 107,720 AED |   │
│  Transact.│ | ↑ 2.1% vs last month         | | ↑ 1.4%      | | ↓ 0.8%      |   │
│  Imports  │ | ▁▂▃▄▄▅▅▆▇▇█ grey area, 12 mo | +-------------+ +-------------+   │
│           │ | Rates 9 Dec  (current)       | +-----------------------------+   │
│  Planning │ +------------------------------+ | !oo  2 bills due this week  |   │
│   ...     │                                  +-----------------------------+   │
│           │ +-------------------------+ +-----------------------------------+  │
│           │ | Spending                | | Cash flow                         |  │
│           │ | Where did it go?        | | Is more coming in?                |  │
│           │ | Rent       ██████████   | | ▆ ▇ ▅ ▃ ▂ ▆   (falls in ember)    |  │
│           │ | Groceries  ██████  (!)  | | [Chart | Table]                   |  │
│  Settings │ +-------------------------+ +-----------------------------------+  │
└───────────┴────────────────────────────────────────────────────────────────────┘
```

`ooo` is the dot motif. `!oo` means its first dot is ember. `(!)` marks an attention item.

### 8.4 Today sketch (phone)

Today lists due items, review work, failed jobs and data-quality warnings, with the last balance update (DAY-01, DAY-02).

```
┌────────────────────────────────┐
│ Today                  10 Dec  │
│ +--------------------------+   │
│ | Planned cash left        |   │
│ | 3,240 AED   <- hero 40px |   │
│ | Balances updated 08:10   |   │
│ +--------------------------+   │
│ Needs you                      │
│ !! Credit card - Overdue       │
│    1,850 AED      [Record]     │
│ !  4 uncategorized entries     │
│                   [Review]     │
│ !  AED->INR rate from 3 Dec    │
│ ✓  Salary recorded             │
├────────────────────────────────┤
│ Today  Txns   +   Ask   More   │
└────────────────────────────────┘
```

`!!` marks a critical item and `!` an attention item. On screen, each uses its status icon and label (Section 5.3).

## 9. Components

### 9.1 Primitives

**Button**

| **Variant**   | **Look**                                                     | **Use**                                                    |
|---------------|--------------------------------------------------------------|------------------------------------------------------------|
| `primary`     | `primary` fill, `primary-foreground` text, pill              | The one main action per view (PRD 12.2)                    |
| `secondary`   | `popover` fill, `border-strong`, `foreground` text           | Other actions                                              |
| `ghost`       | No fill, `muted-foreground` text, `surface-3` on hover       | Toolbar and row actions                                    |
| `destructive` | `ember` fill, `on-ember` text                                | The confirm button inside a destructive confirm dialog only |
| `link`        | `foreground` text, underlined                                | Inline links. Never ember.                                 |

- **Sizes:** `sm` 32 px, `md` 40 px and `lg` 48 px. Icon buttons are square at the same heights.
- **Coarse pointers:** every size grows to at least 44 px (DS-16).
- **Row actions:** a delete in a row is a `ghost` button with a trash icon. It opens the confirm dialog, and only that dialog shows ember.

**Inputs**

- Fill `popover`, border `input`, radius 10 px and height 40 px. Placeholders use `subtle-foreground`.
- **Amount fields:** accept digits and one decimal point, with or without grouping commas. When the field loses focus, it shows the grouping of its currency (DS-21). The value sent to the API is a plain decimal string.
- **Errors** (UX-05):
  - ember border, plus an ember message with an icon under the field
  - linked through `aria-describedby`
  - valid input is kept
- **Amount fields:**
  - use `inputmode="decimal"`, with the currency select attached
  - parse with the decimal library, never `Number`
  - the server re-validates everything (FRE-03)

**Other primitives**

| **Primitive**          | **Notes**                                                                                  |
|------------------------|--------------------------------------------------------------------------------------------|
| Select, Combobox       | Combobox uses cmdk for accounts, payees and categories                                     |
| Checkbox, Radio, Switch | `input` border. The checked state uses a `primary` fill and a dark mark.                  |
| Segmented control      | Radix ToggleGroup, pill. For period and chart or table toggles.                            |
| Date range picker      | react-day-picker with presets: this month, last month, this year, last 12 months, custom   |
| Dialog, AlertDialog    | AlertDialog for destructive actions. The title names the action, the body states the effect (PRD 12.2), focus starts on Cancel, and the confirm button names the action ("Delete 3 documents"). |
| Sheet, Drawer          | Drawer on phones for capture and filters                                                   |
| Tooltip, Popover       | Tooltip for short hints. Popover for term help (UX-06).                                    |
| Toast                  | sonner, on `popover`. Errors use the critical icon and show the correlation ID. Never the only signal that money posted: the screen updates too. |
| Skeleton               | `popover` blocks. No shimmer under reduced motion.                                         |
| Badge                  | The status styles in Section 5.3                                                           |
| Command palette        | cmdk, opened with Ctrl+K or Cmd+K. Pages, accounts and actions.                            |

**Table**

- Built on TanStack Table.
- **Header:** sticky, `caption` size in `subtle-foreground`, sentence case, with `aria-sort` on sortable columns.
- **Rows:** 40 px high, 48 px on coarse pointers. Hover is `popover`. Selected is `surface-3` with a 2 px `foreground` bar on the left. No zebra stripes.
- **Numeric columns:** right-aligned with `tabular-nums`. Dates use `tabular-nums` too.
- **Long text:** payees and notes truncate with an ellipsis. The full text is in a tooltip and in the detail view.
- **Totals row:** weight 500 with a `border-strong` line above.
- **Volume:** more than 100 rows are virtualised with TanStack Virtual.
- **Phones:** below 768 px, rows become stacked cards, so there is no horizontal scroll.

### 9.2 Finance components

These live in `shared/ui/finance`. They take decimal strings from the API and format them with `shared/money`.

**MoneyAmount**

- **Props:** `value` (decimal string), `currency`, an optional `converted` amount with its FX basis, `sign` (`auto` or `always`), `size` (`hero`, `figure`, `body` or `table`) and `tone` (`default` or `attention`).
- **Format:**
  - uses `Intl.NumberFormat(...).formatToParts` on the decimal string, with `currencyDisplay: "code"`, so AED, INR and USD are never ambiguous
  - **grouping by currency (DS-21):** INR formats with the `en-IN` locale, so `1234567.5` shows as 12,34,567.50 INR. Every other currency formats with `en-AE`, so the same value in AED shows as 1,234,567.50 AED. The decimal point is "." in both. The user's browser locale never changes this.
  - the currency part is smaller and in `muted-foreground`
  - shows the currency's full minor units
  - compact forms appear only on chart axes: "12.5K" and "4.1M" for Western grouping, "41.2L" (lakh) and "1.3Cr" (crore) for INR
- **Negative values:** shown with a true minus sign (U+2212).
- **Converted amounts:**
  - show `≈ 1,520.00 INR` under the original, with a `FreshnessChip` (DS-10)
  - a missing rate shows "Incomplete" instead of a number
- **Never** does arithmetic on the value.

**Other components**

| **Component**       | **Behaviour**                                                                                                                 |
|---------------------|-------------------------------------------------------------------------------------------------------------------------------|
| `HeroFigure`        | A label, a `MoneyAmount` at `hero` size, a `DeltaChip` and a freshness line. One per view (DS-08).                            |
| `StatTile`          | A label, a value at `figure` size, an optional `DeltaChip` and sparkline. The whole tile links to its source breakdown (DSH-01, DSH-03). |
| `DeltaChip`         | An arrow, the signed change and the period ("vs last month"). The caller sets `tone`, because whether up is good depends on the metric. `neutral` uses `muted-foreground`; `attention` uses ember on `ember-wash`. |
| `FreshnessChip`     | Current: "Rates 9 Dec" in `muted-foreground` with a clock icon. Borrowed: attention, "Rate from 3 Dec" (AD-25). Missing: critical, "Incomplete". |
| `JobStateChip`      | Queued, running, done or failed, using the status styles (PRD 12.2).                                                           |
| `AttentionItem`     | Used on Today. A status icon, a title, a one-line reason, the due date and one action button. Sorted critical first, then attention, then info. |
| `DueItemRow`        | Shows the expected amount and a "Record" button that opens a prefilled form. Nothing posts by itself (AD-27).                 |
| `TransactionRow`    | Date, payee and note, category, account and amount. Labels can be edited inline and show a history icon once changed (AD-33). A reversed posting shows a "Reversed" badge, a struck-through amount in `subtle-foreground` and a link to its correction (AD-31). |
| `ProgressMeter`     | For budgets and savings goals. Track `chart-grid`, fill `chart-2`, and ember fill when over. A 2 px `foreground` tick marks where you should be by today. The text above says "1,240 of 2,000 AED · 62%". |
| `DraftPreview`      | For AI and voice capture. Shows every field that will post, plus the draft version. Low-confidence fields are attention-marked with "Check". The transcript can be edited (UX-07). Buttons: "Confirm and post" (`primary`) and "Discard" (`ghost`). Any change creates a new version and resets confirmation. The voice state line says "Saying yes does not post. Press Confirm." (AIV-06, VOI-07). |
| `CitationChip`      | Every number in an AI answer comes from a number slot (AD-12). It renders as a `MoneyAmount` with a dotted underline that opens its source, the query and its rows, in a side panel. |
| `VoiceStateIndicator` | Idle, connecting, listening, thinking, speaking, interrupted or error, each with an icon and a label. Listening shows the ember dot. Announced through a polite live region. |
| `EmptyState`        | A 24 px icon in `subtle-foreground`, one sentence and one action (PRD 12.2).                                                  |
| `ErrorState`        | The problem title, what to do next and the correlation ID with a copy button. No technical details (PRD 12.2, ARCHITECTURE 10.3). |
| `FilterBar`         | One row above all charts: date range, account, category, currency and country (DSH-05). State lives in URL search params, as IDs only (FRE-04). Filters survive list-to-detail moves (PRD 12.2). |

## 10. Charts

All charts use shadcn Chart on Recharts and the presets in `shared/ui/charts`. Features never import Recharts directly (DS-19).

### 10.1 ChartCard

Every chart sits in a `ChartCard` with:

- **Header:**
  - a title, and a plain-language question as a subtitle in `subtle-foreground`, such as "Where did it go?" (UX-06)
  - a chart or table segmented control, and an optional menu
- **Body:** the chart, or the same data as a table (DS-11).
- **Footer:** a one-sentence summary in `muted-foreground`, such as "Spending was 8,420 AED, 12% below last month." It is built from the data by a fixed template per chart type, not by AI.
- **Accessible name:** the chart's `aria-label` is its title. The summary is its description.

### 10.2 Colour by job

| **Series in the chart**               | **Colours**                                     | **Validated separation** |
|---------------------------------------|-------------------------------------------------|--------------------------|
| One series                            | `chart-2`                                       | Not applicable           |
| Focus plus context                    | `chart-1` (ember) plus `chart-3`                | ΔE 21.4, CVD 15.1        |
| Focus plus planned                    | `chart-1` plus `chart-4` dashed                 | ΔE 25.8, CVD 13.1        |
| Two neutral series                    | `chart-2` plus `chart-4`                        | ΔE 27.8, CVD 27.8        |
| One series plus planned               | `chart-2` plus `chart-4` dashed                 | ΔE 27.8, CVD 27.8        |
| Magnitude (heatmap)                   | `ramp-1` to `ramp-7`                            | Lightness steps steadily |

- **Never** put `chart-3` in the same chart as `chart-2` or `chart-4`. The pairs fail the normal-vision floor (ΔE 13.1 and 14.8).
- **Never more than two coded series** (DS-12). A third goes to small multiples, ranked bars or an "Other" group.
- **A single series is grey, not ember.** Ember there would say "look here" all the time and lose its meaning.

### 10.3 Which chart for which question

| **Question**                              | **Form**                                  | **Encoding**                                                                 |
|-------------------------------------------|-------------------------------------------|------------------------------------------------------------------------------|
| How is my net worth or balance changing? (DSH-01) | Area, one series                  | `chart-2` line with a gradient wash. 8 px marker on the latest point.        |
| Is more coming in than going out? (DSH-02) | Net cash flow bars by month              | `chart-2` above zero, ember below zero. Income and expense in the tooltip and table. |
| Where did it go?                          | Ranked horizontal bars, top 8 plus "Other" | `chart-3`. Over-budget or selected category in ember with an icon. Values at the bar ends. |
| Am I within budget?                       | Bullet bars: actual bar plus budget tick  | `chart-2` actual, ember when over. 2 px `foreground` budget tick.            |
| Which budgets are off, and by how much?   | Diverging bars from zero                  | Under in `chart-3`, over in ember. Zero line `chart-axis`.                    |
| Am I on plan?                             | Line                                      | Actual `chart-2` solid, plan `chart-4` dashed, both labelled at the line ends. |
| This year against last year               | Line                                      | This year ember (focus), last year `chart-3`                                  |
| What does this loan cost?                 | Stacked bars: principal plus interest     | Principal `chart-2`, interest ember. 2 px gap between segments.               |
| When do I spend?                          | Calendar heatmap                          | `ramp-1` to `ramp-7`, with a ramp legend                                      |
| Was this remittance rate good?            | Line of rate history                      | `chart-2`. The transfer's rate as an ember marker with a label.              |
| Trend inside a tile                       | Sparkline                                 | 1.5 px `chart-2`, no axes, a dot on the last point                            |

Savings goals use `ProgressMeter`, not a chart. A single headline uses `StatTile`, not a chart.

### 10.4 Marks

- **Lines:** 2 px with round joins. Planned lines dash at 4 px on and 4 px off.
- **Markers:** 8 px, shown only on hover, the latest point and annotations. They have a 2 px ring in the surface colour.
- **Bars:** at most 24 px thick, with 4 px rounded data ends anchored to the baseline and a 2 px gap between adjacent bars and segments.
- **Area wash:** a vertical gradient of the series colour from 28% at the line to 0% at the baseline, as in the reference. Only single-series areas get a wash. Multi-series charts use lines only.
- **Grid:** horizontal hairlines only, 1 px `chart-grid`, at most 5 ticks. No vertical grid.
- **Axes:** tick labels in `caption` size, `subtle-foreground` and `tabular-nums`, with compact money in the chart's currency ("12.5K", or "41.2L" for INR, DS-21). The zero line uses `chart-axis`. One y-axis only (DS-13).
- **Labels:**
  - direct labels on at most a few points: line ends, the latest value and the focus bar
  - never a label on every point
  - label text uses text tokens, never the series colour
- **Legend:** for two series, above the plot, plus direct labels.
- **Incomplete data:**
  - marks that use a borrowed rate get a 45° hatch (1 px `chart-3` lines, 4 px apart)
  - values with a missing rate are left out, and the card header shows "Incomplete" with a count

### 10.5 Interaction

- **Hover:** line and area charts show a vertical crosshair in `chart-axis` and a tooltip. Bars and cells show a tooltip per mark.
- **Tooltip:** `popover` with `border-strong`, radius 10 px. It shows the date and each value as a `MoneyAmount`, with the original currency where it differs.
- **Hit targets:** larger than the marks. A whole bar column triggers its tooltip.
- **Keyboard:** Recharts' accessibility layer moves between points with the arrow keys. The tooltip follows.
- **Drill down:** clicking a mark opens the matching filtered transaction list (PRD 12.2 source links).
- **Loading:**
  - the first load shows a skeleton in the chart's shape
  - a refetch keeps the previous frame at 60% opacity with a small spinner in the header, never a blank chart
- **Animation:** only on the first load (at most 400 ms), and none under reduced motion.

### 10.6 Performance

- The server aggregates data to the display bucket: day, week or month. The client never plots raw transactions.
- At most 400 points per series.
- The dashboard loads from one endpoint in one database snapshot (ARCHITECTURE 10.3).

## 11. Icons and Motifs

**Icons.** lucide-react through one `Icon` wrapper with a stroke width of 1.5.

- **Sizes:** 16 px inline and in tables, 20 px in buttons and navigation, 24 px in empty states.
- **Accessibility:** decorative icons are `aria-hidden`. An icon-only button has an `aria-label`.
- **Status icons** are fixed in `icons.ts` (Section 5.3), so the same state always has the same icon.

**Motifs from the reference**, for overview screens only:

- **Dot motif.** Three 6 px dots in `chart-axis` at the top left of a card. The first dot turns ember when the card holds an attention item. The card also shows the item as text.
- **Watermark.** One large lucide glyph behind a card's content at 5% white, `aria-hidden`, such as the percent sign behind a rate tile. Never behind a table or a form.
- **Question subtitles.** Cards ask the question they answer, as in the reference's "What happened this week?"

**Not used from the reference:**

- the giant gradient poster title
- candlestick charts
- the phone status bar

## 12. Motion

| **Kind**                         | **Duration** | **Easing**                     |
|----------------------------------|--------------|--------------------------------|
| Hover, press, toggle             | 120 ms       | `cubic-bezier(0.2, 0, 0, 1)`   |
| Popover, menu, tooltip enter     | 200 ms       | Same                           |
| Dialog, sheet enter              | 320 ms       | Same                           |
| Exit                             | 75% of enter | Same                           |

- Under `prefers-reduced-motion`, transforms and pulses stop. Only short opacity fades remain.
- Money values never animate (DS-14). A new value replaces the old one.
- Charts animate only on the first load (Section 10.5).

## 13. Accessibility

The target is WCAG 2.2 AA (UX-02). On top of the DS rules:

- **Structure:** landmarks (`header`, `nav`, `main`), a skip link, and headings in order.
- **Keyboard** (UX-03): every flow works without a mouse, with no keyboard traps. The table, chart and command palette have full keyboard support.
- **Forms** (UX-05): visible labels, field-level errors linked to their fields, and an error summary at the top of long forms.
- **Charts** (UX-04): name, summary and table view (DS-11).
- **Live regions:** toasts, voice state and job state changes are announced politely. Errors that block an action are announced assertively.
- **Zoom and reflow:** content reflows at 320 CSS px and works at 200% zoom.
- **Forced colours:** borders stay, and status icons keep the meaning when colours are replaced. Gradients and shadows drop away, which is acceptable.
- **Reduced transparency:** glass falls back to solid (DS-15).
- **Language:** `lang="en"` on the document.

## 14. Content and Copy

- **Plain words** (UX-06). Explain financial terms where they appear, with a short text and an example, in a popover.
- **Verbs on buttons:** "Record payment" and "Confirm and post", not "Submit" or "OK".
- **Errors:** say what happened and what to do next.
- **Attention text gives the reason and the size:** "Over by 120 AED", not "Warning".
- **Dates:** "10 Dec 2026", in the time zone from settings. Recent events may say "2 h ago", with the exact time in a tooltip.
- **Amounts:** always with the currency code, and grouped for that currency: 12,34,567.00 INR, 1,234,567.00 AED (DS-21).
- **Empty states:** name the next action (PRD 12.2).

## 15. Implementation: `theme.css`

This is the starting file for `apps/web/src/shared/ui/theme.css`. It is the only place colour values appear (DS-02).

```css
@import "tailwindcss";
@import "tw-animate-css";
@import "@fontsource-variable/inter";

:root {
  color-scheme: dark;

  /* Surfaces */
  --background: #0a0a0b;
  --card: #141416;
  --popover: #1c1c1f;
  --surface-3: #242428;

  /* Text */
  --foreground: #f2f2f3;
  --muted-foreground: #a1a1a8;
  --subtle-foreground: #8e8e95;
  --card-foreground: var(--foreground);
  --popover-foreground: var(--foreground);

  /* Neutral actions */
  --primary: #f2f2f3;
  --primary-hover: #ffffff;
  --primary-pressed: #d9d9dc;
  --primary-foreground: #0a0a0b;
  --secondary: var(--popover);
  --secondary-foreground: var(--foreground);
  --muted: var(--popover);
  --accent: var(--surface-3); /* shadcn hover surface, not orange */
  --accent-foreground: var(--foreground);

  /* Ember */
  --ember: #ff5a1f;
  --ember-hover: #ff7a47;
  --ember-pressed: #e04a12;
  --on-ember: #0a0a0b;
  --ember-wash: rgb(255 90 31 / 0.12);
  --destructive: var(--ember);

  /* Lines */
  --border: rgb(255 255 255 / 0.08);
  --border-strong: rgb(255 255 255 / 0.14);
  --input: #75757d;
  --ring: #f2f2f3;

  /* Charts */
  --chart-1: var(--ember);
  --chart-2: #c3c3c8;
  --chart-3: #9a9aa0;
  --chart-4: #6e6e75;
  --chart-grid: #26262a;
  --chart-axis: #3a3a40;
  --ramp-1: #26262a;
  --ramp-2: #3d3d42;
  --ramp-3: #58585e;
  --ramp-4: #77777e;
  --ramp-5: #9b9ba1;
  --ramp-6: #c3c3c8;
  --ramp-7: #ececee;

  /* Material */
  --card-top: #1a1a1d;
  --card-bottom: #121214;
  --card-highlight: rgb(255 255 255 / 0.06);
  --glass: rgb(255 255 255 / 0.06);
  --glass-border: rgb(255 255 255 / 0.1);
  --scrim: rgb(0 0 0 / 0.6);

  /* shadcn sidebar */
  --sidebar: var(--background);
  --sidebar-foreground: var(--muted-foreground);
  --sidebar-primary: var(--primary);
  --sidebar-primary-foreground: var(--primary-foreground);
  --sidebar-accent: var(--card);
  --sidebar-accent-foreground: var(--foreground);
  --sidebar-border: var(--border);
  --sidebar-ring: var(--ring);
}

@theme inline {
  --color-background: var(--background);
  --color-foreground: var(--foreground);
  --color-card: var(--card);
  --color-card-foreground: var(--card-foreground);
  --color-popover: var(--popover);
  --color-popover-foreground: var(--popover-foreground);
  --color-surface-3: var(--surface-3);
  --color-muted: var(--muted);
  --color-muted-foreground: var(--muted-foreground);
  --color-subtle-foreground: var(--subtle-foreground);
  --color-primary: var(--primary);
  --color-primary-hover: var(--primary-hover);
  --color-primary-pressed: var(--primary-pressed);
  --color-primary-foreground: var(--primary-foreground);
  --color-secondary: var(--secondary);
  --color-secondary-foreground: var(--secondary-foreground);
  --color-accent: var(--accent);
  --color-accent-foreground: var(--accent-foreground);
  --color-destructive: var(--destructive);
  --color-ember: var(--ember);
  --color-ember-hover: var(--ember-hover);
  --color-ember-pressed: var(--ember-pressed);
  --color-on-ember: var(--on-ember);
  --color-ember-wash: var(--ember-wash);
  --color-border: var(--border);
  --color-border-strong: var(--border-strong);
  --color-input: var(--input);
  --color-ring: var(--ring);
  --color-chart-1: var(--chart-1);
  --color-chart-2: var(--chart-2);
  --color-chart-3: var(--chart-3);
  --color-chart-4: var(--chart-4);
  --color-chart-grid: var(--chart-grid);
  --color-chart-axis: var(--chart-axis);
  --color-sidebar: var(--sidebar);
  --color-sidebar-foreground: var(--sidebar-foreground);
  --color-sidebar-primary: var(--sidebar-primary);
  --color-sidebar-primary-foreground: var(--sidebar-primary-foreground);
  --color-sidebar-accent: var(--sidebar-accent);
  --color-sidebar-accent-foreground: var(--sidebar-accent-foreground);
  --color-sidebar-border: var(--sidebar-border);
  --color-sidebar-ring: var(--sidebar-ring);

  --font-sans: "Inter Variable", ui-sans-serif, system-ui, sans-serif;

  --text-hero: 3rem;
  --text-hero--line-height: 3.25rem;
  --text-hero--letter-spacing: -0.02em;
  --text-hero--font-weight: 300;
  --text-figure: 2rem;
  --text-figure--line-height: 2.25rem;
  --text-figure--letter-spacing: -0.015em;
  --text-title: 1.25rem;
  --text-title--line-height: 1.75rem;
  --text-title--font-weight: 500;
  --text-heading: 1rem;
  --text-heading--line-height: 1.5rem;
  --text-heading--font-weight: 500;
  --text-body: 0.875rem;
  --text-body--line-height: 1.25rem;
  --text-label: 0.8125rem;
  --text-label--line-height: 1.125rem;
  --text-label--font-weight: 500;
  --text-caption: 0.75rem;
  --text-caption--line-height: 1rem;

  --radius-sm: 0.5rem;
  --radius-md: 0.625rem;
  --radius-lg: 0.75rem;
  --radius-xl: 1rem;
  --radius-2xl: 1.25rem;

  --shadow-popover: 0 8px 24px rgb(0 0 0 / 0.5);
  --shadow-dialog: 0 24px 64px rgb(0 0 0 / 0.6);

  --ease-standard: cubic-bezier(0.2, 0, 0, 1);
}

@layer base {
  * {
    @apply border-border;
  }
  body {
    @apply bg-background text-foreground font-sans text-body antialiased;
    font-variant-numeric: proportional-nums;
  }
  :focus-visible {
    outline: 2px solid var(--ring);
    outline-offset: 2px;
  }
  ::selection {
    background: rgb(242 242 243 / 0.24);
  }
  @media (prefers-reduced-motion: reduce) {
    *,
    *::before,
    *::after {
      animation-duration: 1ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: 1ms !important;
      scroll-behavior: auto !important;
    }
  }
}

@utility surface-card {
  background: linear-gradient(180deg, var(--card-top), var(--card-bottom));
  border: 1px solid var(--border);
  border-radius: var(--radius-xl);
  box-shadow: inset 0 1px 0 var(--card-highlight);
}

@utility surface-flat {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
}

@utility surface-glass {
  background: var(--glass);
  border: 1px solid var(--glass-border);
  backdrop-filter: blur(12px);
  @supports not (backdrop-filter: blur(1px)) {
    background: var(--popover);
  }
  @media (prefers-reduced-transparency: reduce) {
    background: var(--popover);
    backdrop-filter: none;
  }
}
```

After `npx shadcn add`, change these generated parts:

- **`button.tsx`:** the `destructive` variant uses `text-on-ember`, not `text-white` (DS-06). Add `hover:bg-primary-hover` and `active:bg-primary-pressed` to `default`.
- **Every component:** remove any `dark:` classes the generator adds (DS-01).
- **Chart config:** map series keys to `var(--chart-1)` … `var(--chart-4)` only.

## 16. Enforcement

| **Check**                    | **What it does**                                                                                                  |
|------------------------------|-------------------------------------------------------------------------------------------------------------------|
| Token contrast test          | A Vitest unit test reads `theme.css` and checks every pair in Section 17 against its threshold. A token change that breaks AA fails CI. |
| Raw colour search            | CI fails on `#hex`, `rgb(`, `hsl(` or `oklch(` in `apps/web/src` outside `theme.css`, and on arbitrary colour classes such as `bg-[#…]` (DS-02). |
| Dark-variant search          | CI fails on `dark:` in web code (DS-01).                                                                          |
| Import rules                 | ESLint `no-restricted-imports`: `@radix-ui/*`, `recharts`, `cmdk`, `vaul`, `sonner` and `react-day-picker` only inside `shared/ui`. Features import from the `shared/ui` index (DS-19). |
| Style guide route            | `/_design` shows every token, primitive, finance component, status and chart form with sample data. It exists only in development builds. |
| Visual snapshots             | Playwright screenshots `/_design` at 1440 px and 390 px wide. Changes need review.                                |
| Accessibility runs           | Playwright runs axe-core on `/_design` and the core routes (ARCHITECTURE 10.4), and repeats key routes with reduced motion and forced colours emulated. |
| Money format test            | Vitest unit tests on `shared/money`: `1234567.5` gives 12,34,567.50 for INR and 1,234,567.50 for AED and USD; a 17-digit decimal string formats exactly; compact axis labels give "41.2L" and "1.3Cr" for INR (DS-21). |
| Review                       | REVIEW.md 4.8 cites the DS rules.                                                                                 |

## 17. Validation Record

These values were computed with the dataviz palette validator on 10 December 2026. The token contrast test keeps them true.

**Text and control contrast** (WCAG ratio)

| **Foreground**             | **Page `#0A0A0B`** | **Card `#141416`** | **Popover `#1C1C1F`** | **Surface 3 `#242428`** |
|----------------------------|--------------------|--------------------|-----------------------|-------------------------|
| `foreground` `#F2F2F3`     | 17.69              | 16.45              | 15.20                 | 13.82                   |
| `muted-foreground` `#A1A1A8` | 7.71             | 7.17               | 6.62                  | 6.02                    |
| `subtle-foreground` `#8E8E95` | 6.08            | 5.65               | 5.22                  | 4.75                    |
| `ember` `#FF5A1F`          | 6.35               | 5.90               | 5.45                  | 4.96                    |
| `input` `#75757D` (3:1 needed) | 4.33           | 4.03               | 3.72                  | 3.39                    |
| `chart-2` `#C3C3C8`        | 11.27              | 10.48              | 9.68                  | 8.81                    |
| `chart-3` `#9A9AA0`        |                    | 6.57               |                       |                         |
| `chart-4` `#6E6E75` (3:1 needed) |              | 3.64               |                       |                         |

**Filled pairs**

| **Pair**                                   | **Ratio** |
|--------------------------------------------|-----------|
| `primary-foreground` on `primary`          | 17.69     |
| `primary-foreground` on `primary-hover`    | 19.79     |
| `primary-foreground` on `primary-pressed`  | 14.05     |
| `on-ember` on `ember`                      | 6.35      |
| `on-ember` on `ember-hover`                | 7.66      |
| `on-ember` on `ember-pressed`              | 4.86      |
| White on `ember` (forbidden)               | 3.12      |
| `ember` text on `ember-wash` over card     | 5.16      |
| `foreground` on `ember-wash` over card     | 14.39     |
| `muted-foreground` on `ember-wash` over card | 6.27    |

**Chart pairs** (dark mode, surface `#141416`, all pairs)

| **Pair**                    | **Normal ΔE** | **Worst CVD ΔE** | **Result** |
|-----------------------------|---------------|------------------|------------|
| `chart-1` and `chart-3`     | 21.4          | 15.1             | Pass       |
| `chart-1` and `chart-2`     | 25.3          | 19.0             | Pass       |
| `chart-1` and `chart-4`     | 25.8          | 13.1             | Pass       |
| `chart-2` and `chart-4`     | 27.8          | 27.8             | Pass       |
| `chart-2` and `chart-3`     | 13.1          | 13.1             | Fail: never together |
| `chart-3` and `chart-4`     | 14.8          | —                | Fail: never together |

The validator also reports the greys below the chroma floor. That check is for categorical hue palettes and does not apply to emphasis colouring, where grey is the intended context colour.

## 18. Decisions and Open Items

### 18.1 Owner decisions

| **Decision**                 | **Choice**                                                        |
|------------------------------|-------------------------------------------------------------------|
| Theme                        | Dark only                                                         |
| Look                         | The reference image: monochrome, ember accent, card widgets       |
| Libraries                    | Left to the designer                                              |
| Meaning of orange            | "Look here" (option A). No green for good news.                   |
| Digit grouping               | INR uses the Indian system (12,34,567). Every other currency uses Western grouping (1,234,567). |
| Approval                     | The owner approved this document, including the designer calls in 18.2. |

### 18.2 Designer calls, approved by the owner

1. **Card look only on Dashboard and Today.** Work screens are flat and dense.
2. **The minimum grey for text is `#8E8E95`.** The reference's dimmest labels fail WCAG AA.
3. **Ember is `#FF5A1F`.** It matches the reference and passes AA on every surface.
4. **Hero figures use weight 300.**
5. **Currency codes, not symbols.** "AED", never "د.إ".
6. **A single-series chart is grey, not ember.**
7. **Destructive actions show ember only in the confirm dialog.**
8. **The area wash is a 28%-to-0% gradient,** stronger than a flat wash, to match the reference.
9. **The date format is "10 Dec 2026".**
10. **A dev-only style guide route, not Storybook.**

### 18.3 Open items

| **Item**                 | **Question**                                                                                                         |
|--------------------------|----------------------------------------------------------------------------------------------------------------------|
| Logo and wordmark        | None yet. The interim wordmark is "Kanakkupilla" in Inter, weight 500.                                              |
| Flutter tokens (Later)   | When the Flutter app starts, move tokens to one `tokens.json` and generate both `theme.css` and the Dart theme from it, so neither copy drifts. |
