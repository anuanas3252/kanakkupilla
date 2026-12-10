# AlertDialog

Confirms a destructive action (PRD 12.2). Plain dialogs use the same shell.

- `popover` panel, `border-strong`, `radius-2xl`, `shadow-dialog`, over `scrim`.
- The title names the action as a question. The body states the effect, and says when it cannot be undone.
- Focus starts on **Cancel**. The confirm button names the action ("Delete 3 documents") and is the one place a filled ember button appears.
- Escape and Cancel close it without acting.
