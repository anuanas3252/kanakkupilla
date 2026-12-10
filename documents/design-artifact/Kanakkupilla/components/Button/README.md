# Button

Pill buttons for actions: primary, secondary, ghost, destructive and link.

- **Primary** (`primary` fill, `primary-foreground` text) is the one main action per view. It is light grey, never ember.
- **Secondary** (`popover` fill, `border-strong`) for other actions. **Ghost** for toolbar and row actions.
- **Destructive** (`ember` fill, `on-ember` text) only for the confirm button inside a destructive confirm dialog. A delete in a row is a ghost button with a trash icon that opens the dialog.
- **Link** is underlined `foreground` text. Never ember.
- Sizes: `control-sm` 32px, `control-md` 40px, `control-lg` 48px. On coarse pointers every button is at least `target-touch` (44px).
- Label with a verb: "Record payment", "Confirm and post". Never "Submit" or "OK".
- Focus: 2px `ring` outline with a 2px offset.
