# AreaChart

Change over time for one series, such as net worth or a balance (DSH-01).

- `chart-2` line at 2px, with a wash from 28% at the line to 0% at the baseline. Only single-series areas get a wash.
- An 8px marker on the latest point with a direct label. Horizontal `chart-grid` lines only, at most 5 ticks.
- Hover: a `chart-axis` crosshair and a `popover` tooltip with MoneyAmount.
- A single series is grey, not ember: ember would say "look here" all the time.
- Every chart card has a title, a plain-language question, a Chart / Table toggle and a one-sentence summary (DS-11).
