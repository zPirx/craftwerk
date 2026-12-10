---
name: ui-theming
description: Change the look of Craftwerk's Qt panels — colors, splitter handles, selection tints, borders, button styles, and minimum sizes. Use when asked to restyle, recolor, resize, or adjust the visual layout of a panel (Snapshots, Library, and the shared palette they follow). NOT for adding new widgets or logic — styling only.
metadata:
  requires_confirmation: "false"
  write_authority: write
  thinking: "off"
---

# UI Theming — Craftwerk Qt panels

Goal: change panel appearance via Qt stylesheet strings, in source, predictably.
Styling is plain CSS-like strings passed to `setStyleSheet`. The colors and the
shared QSS builders live in ONE module, `src/craftwerk/ui_qt/shared/theme.py`;
a panel imports `theme` and reads its constants — never a hex literal of its own.

## Stop condition

Done when the requested visual change is on disk, ast-parses, and the human has
seen it after a restart. Call
`end_skill("ui-theming")` to release write authority.

## RELOADING A CHANGE

The in-app Restart re-executes the process (`CraftwerkWindow._reexec`, `os.execv`),
so it DOES load edited Python. A change that still does not show after a restart
was not written where the panel reads it.

## The palette (theme.py)

| Constant | Hex | Used for |
|---|---|---|
| `BG` | `#0d1117` | panel + widget background |
| `FG` | `#c9d1d9` | primary text |
| `FG_MUTE` | `#8b949e` | labels, secondary |
| `FG_BRIGHT` | `#ffffff` | hover-bright and selected text |
| `HAIRLINE` | `#2d2d2d` | thin borders and resting splitter handles |
| `SCROLL` / `SCROLL_HOVER` | `#30363d` / `#3f4754` | scrollbar and handle, resting and hover |
| `ACCENT_BLUE` | `#1f6feb` | info accent |
| `SELECT_BG` | `#094771` | selected list/tree item |

Read `theme.py` for the rest; a new color is a new constant there, never a literal
in a panel. Both `snapshots_panel.py` and `library.py` (under
`src/craftwerk/ui_qt/components/`) define module-level `_HANDLE` and `_SELECT`
from these constants, reused across their widgets. Change the handle/selection
look in ONE place per file by editing those, or the constant they read.

## Where each element lives

Line numbers drift — search for the name, never trust a number.

**snapshots_panel.py** (`_SnapshotSection.__init__`):
- `_HANDLE`: splitter handle idle+hover. `_SELECT`: selected-item tint (list).
- buttons: `btn_create` (neutral) and `btn_restore` (green, `theme.GOOD`), each an
  f-string block of theme constants; `sort_box`: the sort combo.
- `self.split.setStyleSheet(_HANDLE)`: the resize handle.
- `self.list`: the snapshot list. `self.detail`: the detail QLabel.

**library.py** (`LibraryPanel.__init__`):
- `_HANDLE`/`_SELECT`, `self.split`, `self.nav` tree, `self.view` reader.

**theme.py** builders shared by every panel: `tab_qss`, `btn_qss`, `tree_qss`.

## Minimum sizes (the "can't drag narrower" floor)

A splitter pane cannot drag below its child's `setMinimumWidth(...)`. These are
EXPLICIT values we set — change them to change the floor:
- snapshots: `self.list.setMinimumWidth(120)`, `self.detail.setMinimumWidth(180)`.
- library: `self.nav.setMinimumWidth(140)`, `self.view.setMinimumWidth(240)`.

CAVEAT (the implicit floor): even with a small `setMinimumWidth`, Qt enforces a
hidden floor from the widget's `minimumSizeHint()` — the intrinsic width of its
content (a button row, a tab label, a long unbroken word). `setMinimumWidth(0)`
will NOT shrink past a 200px-wide button bar. To go narrower you must ALSO make the
content compact (shorter button text, wrap, icon-only). Lowering the explicit value
is necessary but not always sufficient.

`setChildrenCollapsible(False)` (set on both splitters) blocks dragging a pane to
zero — leave it on unless full-collapse is wanted.

## Persisted layout state (don't break it)

Splitter sizes + tree expand-state persist via `app_config`:
- keys: `snapshot_split_sizes`, `library_split_sizes`, `library_nav_expanded`.
- saved on `splitterMoved` / `itemExpanded|Collapsed`; restored in `__init__`.
- `app_config` is passed in from main_window. If you add a panel, thread it through
  the same way (NOT via the controller — it doesn't expose app_config).

When restyling, do not remove the `splitterMoved`/`_save_sizes` wiring — that's the
persistence, separate from the visual block.

## Procedure

1. Identify the element (table above) and the file/line.
2. Edit the stylesheet string OR the `_HANDLE`/`_SELECT` constant. Prefer the
   constant when the change is handle/selection-wide.
3. For a size change, edit the `setMinimumWidth` value; if it won't shrink, check
   the content's intrinsic width (the implicit-floor caveat).
4. ast-parse the file. Hand the human the change + ask them to restart.
5. `end_skill("ui-theming")`.

## Traps

- A bright accent on a handle hover reads as a screaming line — use `SCROLL_HOVER`.
- A transparent handle lets Qt's default bevel bleed through (looked blue); give the
  handle a solid color instead of `transparent` if a bevel shows.
- Two adjacent panes each with a 1px border across a thin handle read as a doubled
  line — drop the inner-facing border if a seam looks wrong.
- A stylesheet built as an f-string doubles every literal brace (`{{ }}`), as `_HANDLE`
  does; a `%`-format breaks on a literal `%`.
