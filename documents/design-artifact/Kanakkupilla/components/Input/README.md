# Input

Text and amount fields with a visible label, helper text and field-level errors (UX-05).

- Fill `popover`, border `input` (3:1 or more on every surface), radius `radius-md`, height `control-md`.
- Placeholders use `subtle-foreground`. Never use a placeholder instead of a label.
- **Amount fields** use `inputmode="decimal"` with the currency select attached. Parse with the decimal library, never `Number`. The server re-validates.
- **Errors**: `ember` border, an ember message with the `octagon-alert` icon under the field, linked by `aria-describedby`. Keep the valid input.
- Focus: 2px `ring` outline, 2px offset.
