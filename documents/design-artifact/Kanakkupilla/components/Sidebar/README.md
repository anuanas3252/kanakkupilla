# Sidebar

The main navigation: a 240px sidebar from 1024px wide, and a 72px icon rail from 768px (or when collapsed).

- Groups follow PRD 12.1: Today and Dashboard; Money; Planning; Debt and transfers; Assistant and Documents; Settings at the bottom.
- Inactive items `sidebar-foreground`; the active item `sidebar-accent` fill with `foreground` text and `aria-current="page"`.
- A count shows only for items that need attention, in `ember` on `ember-wash`.
- Rail icons carry a Tooltip with the page name.
