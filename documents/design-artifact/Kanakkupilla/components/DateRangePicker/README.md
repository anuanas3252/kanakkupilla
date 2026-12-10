# DateRangePicker

Chooses a period for filters and reports, built on react-day-picker (shadcn Calendar).

- Presets first: this month, last month, this year, last 12 months, custom.
- The range is `surface-3`; its ends are `primary` with `primary-foreground`. Never ember: a selection is not an alert.
- The trigger states the range in words: "1 Dec – 10 Dec 2026".
- The chosen range lives in the URL as dates, so it survives moving between a list and its detail.
