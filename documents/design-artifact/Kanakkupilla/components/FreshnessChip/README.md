# FreshnessChip

Shows how current a converted figure is (DSH-06, PRD 12.2). Also covers the job state chip.

- **Current:** "Rates 9 Dec" in `muted-foreground` with a clock icon.
- **Borrowed** (AD-25, up to 7 days): attention, "Rate from 3 Dec".
- **Missing:** critical, "Incomplete". The total leaves out the unconverted values.
- **Job state:** queued, running, done or failed, using the StatusBadge styles.
- Never show stale data as current.
