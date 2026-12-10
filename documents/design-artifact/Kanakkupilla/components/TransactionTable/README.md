# TransactionTable

The dense work-screen table for transactions, built on TanStack Table with TanStack Virtual past 100 rows.

- Header: `caption` size, `subtle-foreground`, sentence case, `aria-sort` on sortable columns.
- Rows 40px (48px on coarse pointers). Hover `popover`; selected `surface-3` with a 2px `foreground` bar. No zebra stripes.
- Amounts right-aligned with tabular figures, through MoneyAmount.
- Category, payee, note and tags are editable labels; a changed label shows a history icon (AD-33).
- A reversed posting shows a "Reversed" badge and a struck amount; its correction is a new row (AD-31).
- Uncategorized rows show an attention "Needs review" badge.
- Below 768px, rows become stacked cards: no horizontal scroll (UX-01).
