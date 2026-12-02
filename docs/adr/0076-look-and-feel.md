# ADR-0076: Look and feel of a desktop accounting system
Status: **Accepted** (#276) · Date: 2026-12-01

## Context
The owner works in a desktop-style accounting system every day and wants the platform to look and
feel like it: dense lists, actions in a bar, a search that opens any page, and the Segoe UI font.

## Decision
- **We copy how it works and is laid out, not its brand.** The platform keeps its own name,
  colours and icons; no other product's logos, icons or images are used.
- **Font:** "Segoe UI" comes first in the font list. It is used where it is installed (Windows,
  or installed by hand); the font file is not shipped with the platform, because its licence does
  not allow that. Elsewhere the system's own font is used (San Francisco on a Mac).
- **Density:** 14 px text, tighter table rows and inputs, smaller corners, full-width pages up to
  1600 px, and a highlighted row under the pointer.
- **Top bar:** dark, with the workspace, the search, the language and the person.
- **Action bar:** a page's actions sit in a bar under its title.
- **Tell me:** Alt+Q (the physical Q key, so it also works on a Mac) or the search button opens a
  box that finds pages and common actions by every word typed, in the app's language; arrow keys,
  Enter and Escape work as expected. Pages come from the same list as the menu, so a new page is
  found automatically.

## Consequences
- Screens look different on Windows (Segoe UI) and on a Mac (system font); the layout is the same.
- The home page with tiles, list pages with filter and details panes, and card pages with
  collapsible sections follow in their own issues (#277, #278, #279).
