# MoneyAmount

Every money value in the app renders through this component (DS-09).

- Input: `value` as a decimal string from the API, `currency`, optional `converted` amount with its FX basis, `sign`, `size` (`hero`, `figure`, `body`, `table`) and `tone`.
- Formats with `Intl.NumberFormat(...).formatToParts` on the string, `currencyDisplay: "code"`. The code sits after the number, smaller, in `muted-foreground`.
- Full minor units. Negative values use a true minus sign (−). Compact forms like "12.5K" appear only on chart axes.
- `table` size uses tabular figures. Others are proportional.
- A converted amount shows "≈" with its FreshnessChip, under or beside the original (DS-10). A missing rate shows "Incomplete" instead of a number.
- A reversed posting shows its amount struck through in `subtle-foreground`, with a "Reversed" badge in the row.
- Never does arithmetic.
