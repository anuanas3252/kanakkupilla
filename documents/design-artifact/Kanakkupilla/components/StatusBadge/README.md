# StatusBadge

A pill that names a state with an icon and a word. Colour is never the only signal (UX-04).

| Status | Look | Icon |
|---|---|---|
| Critical | `ember` fill, `on-ember` text | `octagon-alert` |
| Incomplete | `ember` fill, `on-ember` text | `circle-dashed` |
| Attention | `ember` text on `ember-wash` | `triangle-alert` |
| Stale rate | `ember` text on `ember-wash` | `clock` |
| Positive | `foreground` on `surface-3` | `circle-check` |
| Info, pending | `muted-foreground` on `surface-3` | `info`, `loader-circle` |

- Attention text gives the reason and the size: "Over by 140.00 AED", not "Warning".
- Positive is calm: there is no green.
