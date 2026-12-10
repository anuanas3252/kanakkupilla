# CitationChip

Every number in an AI answer comes from a number slot filled by a tool result (AD-12), and renders as this chip.

- A MoneyAmount on `popover` with a dotted underline and a small source number. Selected: `surface-3` with an `input` border.
- Selecting it opens the source in a side panel: the query in words, its rows, and a link to the matching transactions.
- Chips are focusable and keyboard operable. The answer text around them renders as text, never HTML (SR-22).
