---
name: ui-theming
description: Change the look of Dev-Center's Qt panels — colors, splitter handles, selection tints, borders, button styles, and minimum sizes. Use when asked to restyle, recolor, resize, or adjust the visual layout of a panel (Snapshots, Library, and the shared palette they follow). NOT for adding new widgets or logic — styling only.
requires_confirmation: false
write_authority: write
thinking: off
---

# UI Theming — Dev-Center Qt panels

Goal: change panel appearance via Qt stylesheet strings, in source, predictably.
Styling is plain CSS-like strings passed to `setStyleSheet`. No theme engine —
each widget carries its own block. The palette below is shared by convention, not
enforced by a constant; keep it consistent by hand.

## Stop condition

Done when the requested visual change is on disk, ast-parses, and the human has
seen it after a FULL relaunch (see the relaunch gotcha). Call
`end_skill("ui-theming")` to release write authority.

## THE RELAUNCH GOTCHA (read first)

The in-app **Restart button does NOT reload edited Python** — it resets Qt state
but already-imported modules stay cached in `sys.modules`. Style edits to a panel
file only show after a TRUE process quit + relaunch. Never tell the human a change
"didn't work" until they've fully relaunched. (Logged: ROADMAP §9 restart-lifecycle.)

## The shared palette (by convention)

| Token | Hex | Used for |
|---|---|---|
| base | `#0d1117` | panel + widget background |
| border | `#1b2230` | widget borders (1px) |
| handle idle | `#2a3140` | splitter handle resting |
| handle hover | `#3d5a80` | splitter handle hover (muted, NOT bright blue) |
| selection | `#26314a` | selected list/tree item (restrained tint) |
| text | `#c9d1d9` | primary text |
| dim text | `#8b949e` | labels, secondary |
| mono accent | `#79c0ff` | monospaced values (sha, seq) |
| restore-green | `#3fb950` | the Restore action only |

Both `snapshots_panel.py` and `library.py` define module-level `_HANDLE` and
`_SELECT` (lines ~11-12) reused across their widgets. Change the handle/selection
look in ONE place per file by editing those constants.

## Where each element lives

**snapshots_panel.py** (`_SnapshotSection.__init__`):
- `_HANDLE` (~11): splitter handle idle+hover.
- `_SELECT` (~12): selected-item tint (list).
- buttons: `btn_create` (~29 neutral), `btn_restore` (~32 green), `btn_refresh` (~37 ghost).
- `self.split.setStyleSheet(_HANDLE)` (~47): the resize handle.
- `self.list` (~51): the snapshot list. `self.detail` (~60): the detail QLabel.

**library.py** (`LibraryPanel.__init__`):
- `_HANDLE`/`_SELECT` (~11-12), `self.split` (~43), `self.nav` tree (~48),
  `self.view` reader (~57).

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
4. ast-parse the file. Hand the human the change + remind them: FULL relaunch.
5. `end_skill("ui-theming")`.

## Traps

- Bright `#2f81f7` on a handle hover reads as a screaming line — use muted `#3d5a80`.
- A transparent handle lets Qt's default bevel bleed through (looked blue); give the
  handle a solid color instead of `transparent` if a bevel shows.
- Two adjacent panes each with a 1px border across a thin handle read as a doubled
  line — drop the inner-facing border if a seam looks wrong.
- f-string/`%`-format inside a stylesheet string breaks on literal `%`/`{}` — these
  blocks use plain concatenation; keep it that way.
