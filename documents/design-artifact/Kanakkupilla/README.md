Kanakkupilla is a personal finance app for one owner. Personal money, in plain numbers. The interface is **dark only**. Almost everything is white or grey, and one ember orange appears only where you must look. Key numbers are large and light, not bold. In code, these tokens live in `apps/web/src/shared/ui/theme.css` (Tailwind CSS v4 `@theme`, shadcn/ui variable names) under the same names.

## Content

- Use plain words. Explain a financial term where it appears, with a short text and an example.
- Use sentence case everywhere, including buttons and table headers. No all-caps labels, no emoji, no exclamation marks.
- Put a verb on every button: "Record payment", "Confirm and post", "Import statement". Never "Submit" or "OK".
- Give attention text a reason and a size: "Over by 140.00 AED", not "Warning".
- Write errors as what happened plus what to do next: "Budgets did not load. Try again." Show the correlation ID, never technical details.
- Write dates as "10 Dec 2026". Write amounts with the currency code after the number: "1,850.00 AED". Never use currency symbols. Group digits by the currency: INR uses the Indian system ("12,34,567.00 INR"), every other currency uses Western grouping ("1,234,567.00 AED").
- Give each overview card a question as its subtitle: "Where did it go?", "Is more coming in than going out?"
- Give every empty state one next action.

## Colour

- There is one theme, `dark`. Never add a light theme, a theme switch or `dark:` variants.
- Surfaces step up in lightness: `background` (page), then `card`, `popover`, `surface-3`.
- Set content in `foreground`, secondary text in `muted-foreground`, and captions, axis ticks and placeholders in `subtle-foreground`. Nothing is dimmer than `subtle-foreground`.
- `border` and `border-strong` are decorative. Edges that identify a control use `input`.
- The primary action uses `primary` (light grey) with `primary-foreground`. It is never orange.
- Take colours only from tokens. No raw hex values in components.

### Ember means "look here"

Use `ember` only for:

- over budget, overdue, due today and needs review
- a failed import, job, backup or sign-in check
- a stale or missing exchange rate, and an incomplete total
- a fall that matters, such as net worth down
- the focus series of a comparison chart
- a live microphone
- the confirm button of a destructive action, inside its confirm dialog
- a form field error

Everything else stays neutral: links, selection, focus, navigation, primary buttons, income, gains and success. There is no green. Good news uses `foreground` with **+**, **↑** or a check icon.

Filled ember always carries `on-ember` text. White on ember fails contrast (3.12).

### Status

Every status shows an icon and a word as well as its colour.

| Status | Look | Icon |
|---|---|---|
| Critical | `ember` fill, `on-ember` text | `octagon-alert` |
| Incomplete | `ember` fill, `on-ember` text | `circle-dashed` |
| Attention | `ember` text on `ember-wash` | `triangle-alert` |
| Stale rate | `ember` text on `ember-wash` | `clock` |
| Positive | `foreground` on `surface-3` | `circle-check` |
| Info | `muted-foreground` on `surface-3` | `info` |
| Pending | `muted-foreground` on `surface-3` | `loader-circle` |

## Type

- One family: Inter Variable, self-hosted from `fonts/` (SIL Open Font License 1.1). Never load fonts from a CDN.
- Use the styles `hero`, `figure`, `title`, `heading`, `body`, `label` and `caption`. The minimum size is 12px.
- Use one `hero` figure per view, at weight 300. Other key figures use `figure`.
- Figures are proportional by default. Use tabular figures only in table numeric columns and chart axes.
- Never use gradient text.

## Space, shape and elevation

- Space on a 4px base, `space-1` to `space-12`. Pad cards with `space-5` (`space-4` on phones) and gap them with `space-4`.
- Round with `radius-sm` (checkboxes, small chips), `radius-md` (inputs, menus), `radius-lg` (tables, flat panels), `radius-xl` (cards), `radius-2xl` (hero cards, dialogs) and `radius-full` (buttons, badges, pills).
- Cards have no drop shadow. A card is a gradient from `card-top` to `card-bottom`, a 1px `border` and the `card-inset` highlight.
- Menus, popovers and tooltips use `popover`, `border-strong` and `shadow-popover`. Dialogs and sheets add `shadow-dialog` over `scrim`.
- Glass (`glass`, `glass-border`, 12px blur) is only for small overlay pills, such as a link floating over a chart. It falls back to `popover`. Never put it on tables or lists.

## Layout and density

- **Overview screens** (Dashboard, Today): a bento grid of gradient cards, 12 columns from 1280px, 6 from 768px and 1 below. One hero figure. The dot motif and a watermark glyph are allowed.
- **Work screens** (transactions, imports, accounts, loans, budgets, reports, forms, settings): flat `card` panels with a 1px `border`, dense 40px table rows, no motifs.
- The shell has a `sidebar-width` sidebar from 1024px, a `rail-width` icon rail from 768px, and below that a top bar with five bottom tabs: Today, Transactions, Add, Ask and More. Content stops at `content-max`. No horizontal scroll at any width.

## Charts

- Colour at most two series, and only with these pairs:

| Series | Colours |
|---|---|
| One series | `chart-2` |
| Focus plus context | `chart-1` (ember) plus `chart-3` |
| Focus plus planned | `chart-1` plus `chart-4` dashed |
| Two neutral series | `chart-2` plus `chart-4` |
| Magnitude | `ramp-1` to `ramp-7` |

- Never put `chart-3` with `chart-2` or `chart-4`: they cannot be told apart.
- A single series is grey, not ember.
- Draw lines at 2px. Show 8px markers only on the latest point, on hover and on annotations.
- Keep bars at most 24px thick, round only the data end (4px), and leave 2px between bars and segments.
- Give only single-series areas a wash, from 28% at the line to 0% at the baseline.
- Use horizontal `chart-grid` lines only, at most 5 ticks, and one y-axis. Zero lines and the crosshair use `chart-axis`.
- Set chart text in text tokens, never in the series colour.
- Never use pie, donut, dual-axis, 3D or candlestick charts. Parts of a whole use ranked bars.
- Give every chart a card with a title, a plain-language question, a Chart / Table toggle and a one-sentence summary.
- Hatch values that use a borrowed exchange rate at 45° (1px `chart-3` lines, 4px apart). Leave out values with no rate, and mark the card "Incomplete".
- While data reloads, keep the previous chart at 60% opacity. Never show a blank chart.

## Iconography

- Use lucide icons at stroke width 1.5, in 16px (inline and tables), 20px (buttons and navigation) and 24px (empty states).
- Hide decorative icons from screen readers. Give icon-only buttons an `aria-label`.
- Status icons are fixed (see Status), so a state always has the same icon.
- There is no logo yet. Set the name "Kanakkupilla" in Inter at weight 500.
- **Dot motif** (overview cards only): three 6px dots in `chart-axis` at the top left of a card. The first dot turns `ember` when the card holds an attention item, and the card also says so in words.
- **Watermark** (overview cards only): one large lucide glyph behind the content, in `foreground` at 5% opacity, hidden from screen readers.

## Motion

- Use `duration-fast` for hover and press, `duration-base` for popovers and menus, and `duration-slow` for dialogs and sheets, all with `ease-standard`.
- Under reduced motion, stop transforms and pulses. Keep only short fades.
- Money values never animate: no count-up and no tweening.

## Accessibility

- Meet WCAG 2.2 AA. Every text token passes 4.5:1 on every surface it is noted for. `input` borders and chart marks pass 3:1.
- Show focus as a 2px `ring` outline with a 2px offset. Never remove it, never colour it ember.
- Make targets at least 24px, and at least `target-touch` (44px) on coarse pointers.
- Give every chart an accessible name, a text summary and a table view.
- Give form errors at the field, linked to it, and keep valid input.
- Under forced colours, borders and status icons carry the meaning.

## Rules

These rules have IDs that reviews cite.

- **DS-01** Dark only.
- **DS-02** Colour values live only in tokens.
- **DS-03** Ember marks only what "Ember means look here" lists.
- **DS-04** Every status has an icon and a word.
- **DS-05** Text meets 4.5:1 (3:1 at 24px and up). Control borders and chart marks meet 3:1.
- **DS-06** Filled ember carries `on-ember`, never white.
- **DS-07** Focus is always visible, and never ember.
- **DS-08** One hero figure per view.
- **DS-09** Money renders only through MoneyAmount.
- **DS-10** A converted amount shows its original and its FX basis.
- **DS-11** Every chart has a name, a summary and a table view.
- **DS-12** At most two coloured series, from the allowed pairs.
- **DS-13** No pie, donut, dual-axis, 3D, candlestick or gradient-text charts.
- **DS-14** Motion respects reduced motion. Money never animates.
- **DS-15** Glass only on small overlays, with a solid fallback.
- **DS-16** Targets at least 24px, 44px on coarse pointers.
- **DS-17** Untrusted text renders as text.
- **DS-18** Fonts, icons and images are bundled. No CDN.
- **DS-19** Features use the shared UI components, not the UI libraries directly.
- **DS-20** A new component or variant gets a preview here.
- **DS-21** Digit grouping follows the currency: Indian for INR, Western for every other currency.
