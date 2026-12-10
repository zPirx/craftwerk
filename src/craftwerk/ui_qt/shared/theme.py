"""ONE theming home (patch484). Pure: constants + QSS strings + widget
factories reading settings dicts. No store, no controller, no project_path."""
from PySide6.QtWidgets import QPushButton, QWidget, QLabel
from PySide6.QtCore import Qt
import re
from agentkern.config import key_default, keys_in_group
from craftwerk.ui_qt.shared import host_keys as _host_keys  # noqa: F401 - declares craftwerk's keys first

# --- palette constants (the de-facto colors swept from the census) ---
BG          = "#0d1117"
BG_HEADER   = "#161b22"
FG          = "#c9d1d9"
FG_MUTE     = "#8b949e"
FG_FAINT    = "#6e7681"
HAIRLINE    = "#2d2d2d"
LINK        = "#58a6ff"

# --- 1137 palette step 1 --- (layout s2.2: name the heavy unnamed hexes)
# DECISION 2026-07-14: FG (#c9d1d9, UI body) and EDITOR_FG kept SPLIT -
# #d4d4d4/#1e1e1e are the editor/terminal color family, not near-dups of the
# GitHub-dark UI family. Near-dup greens (#3ddc97/#56d364/#7fe0c3) snap to GOOD
# at sweep time (step 2).
WARN          = "#d29922"   # warning/amber            (37 uses at census)
EDITOR_FG     = "#d4d4d4"   # editor/terminal body text (68)
EDITOR_BG     = "#1e1e1e"   # editor background         (31)
HIGHLIGHT     = "#a5d6ff"   # string/highlight          (24)
BG_DEEP       = "#141414"   # deep background           (11)
BORDER_RAISED = "#3d3d3d"   # raised border              (7)
# --- 1143 chrome tokens --- (main_window_styles sweep additions)
FG_BRIGHT     = "#ffffff"   # hover-bright text
FG_DISABLED   = "#4a4a4a"   # disabled controls
SCROLL        = "#30363d"   # scrollbar handle
SCROLL_HOVER  = "#3f4754"   # scrollbar handle hover
# --- 1144 hover/raised tokens --- (terminal sweep; hover variants are a ROLE, not near-dups)
GOOD_HOVER    = "#56d364"   # success hover
BAD_HOVER     = "#ff7b72"   # danger hover
BG_RAISED     = "#21262d"   # raised control background
# --- 1145 tokens --- (skill_panel sweep)
ACCENT_BLUE   = "#1f6feb"   # read-authority / info accent
ACCENT_PURPLE = "#a371f7"   # L2/roll-up badge accent
SELECT_BG     = "#094771"   # list-item selection background; apply_highlight rebinds it to the user's colour
SELECT_BG_DEFAULT = SELECT_BG  # the selection colour when highlight_color is unset
GOOD_DIM      = "#2d4a32"   # success disabled/dim
BAD_DIM       = "#4a2d2d"   # danger disabled/dim
LINK_PRESSED  = "#56aef7"   # link pressed
WARN_HOVER    = "#f0b429"   # warning hover
FG_DIM        = "#484f58"   # dim control text (near-dup audit: step 5)
FG_SOFT       = "#bcc4cc"   # secondary text a notch below EDITOR_FG (skill descriptions)
FG_TERM_DIM   = "#a0a8b0"   # terminal text with the dim-terminal-font setting on
STALE         = "#e0af68"   # a stale file in the active-files list
SPLIT_PRESSED = "#3d444d"   # splitter handle while dragged
# --- 1147 fill tokens --- (workspace sweep; filled hover backgrounds)
GOOD_FILL     = "#238636"   # success filled hover bg
BAD_FILL      = "#da3633"   # danger filled hover bg
BG_HOVER      = "#2d333b"   # neutral hover bg
LINK_ALT    = "#79c0ff"
GOOD        = "#3fb950"
BAD         = "#f85149"

# --- 1148 button factory probe (step-4 seam; roles -> (fg, hover_bg)) ---
_BTN_ROLES = {
    "link":   (LINK, ACCENT_BLUE),
    "good":   (GOOD, GOOD_FILL),
    "bad":    (BAD, BAD_FILL),
}

def tab_qss(style="flat", px=11):
    """QTabBar QSS by variant. 'flat' = current (square, top-accent). 'rounded' =
    rounded top corners, vertically-centered text, filled selected tab. Theme
    Manager selects via settings['tab_style']."""
    if style == "rounded":
        return (
            f"QTabBar {{ font-weight: bold; font-size: {px}px; }}"
            f"QTabBar::tab {{ background: {EDITOR_BG}; color: {FG_MUTE}; "
            f"  padding: 6px 14px; margin-right: 2px; border: 1px solid {HAIRLINE}; "
            f"  border-bottom: none; border-top-left-radius: 6px; "
            f"  border-top-right-radius: 6px; font-weight: bold; font-size: {px}px; }}"
            f"QTabBar::tab:selected {{ background: {BG_RAISED}; color: {LINK_ALT}; border-top: 2px solid {LINK_ALT}; }}"
            f"QTabBar::tab:hover {{ color: {FG}; }}"
        )
    # flat (default) - the current look, verbatim
    return (
        f"QTabBar {{ font-weight: bold; font-size: {px}px; }}"
        f"QTabBar::tab {{ background: {EDITOR_BG}; color: {FG_MUTE}; padding: 2px 12px; "
        f"  border: 1px solid {HAIRLINE}; font-weight: bold; font-size: {px}px; }}"
        f"QTabBar::tab:selected {{ background: {BG_DEEP}; color: {LINK_ALT}; "
        f"  border-bottom: none; border-top: 2px solid {LINK_ALT}; }}"
    )


def btn_qss(role, px=None, settings=None):
    """Filled rounded button QSS by role. The step-4 factory seam - style comes
    from tokens, size tiers stay qtflex's job (never setFixedWidth a bar member).
    px=None reads button_font_size (1157); pass settings for the LIVE value."""
    fg, hover = _BTN_ROLES[role]
    if px is None:
        px = px_for("button_font_size", settings)
    return (
        f"QPushButton {{ color: {fg}; background: {BG_RAISED}; "
        f"border: 1px solid {HAIRLINE}; border-radius: 6px; "
        f"padding: 3px 10px; font-weight: bold; font-size: {px}px; }} "
        f"QPushButton:hover {{ background: {hover}; color: {EDITOR_FG}; }}"
    )

# --- font scale + element size (layout s1.2 / s7 step 3; 1157) ---
# The px per role IS the stored value. No base, no multiplier, no offset:
# round(base*ratio) STALLS some roles while jumping others (base 12->13 leaves a
# 0.8 role at 10 and sends a 1.2 role 14->16), which breaks the "+/-1 to all"
# contract. The relative shape is the numbers themselves; the global stepper adds
# the same integer to every LINKED role.
# ONE defaults home: agentkern.config's _REGISTRY (1156). Never a table here.
FONT_MIN, FONT_MAX = 8, 32
ELEM_MAX = 64


def _raw(key, settings, fallback):
    v = (settings or {}).get(key)
    if v is None:
        v = key_default(key, fallback)
    try:
        return int(v)
    except (TypeError, ValueError):
        return int(key_default(key, fallback))


_HEX6 = re.compile(r"^#[0-9a-fA-F]{6}$")


def highlight_color(settings=None):
    """The selection colour: the user's highlight_color when it reads #rrggbb, else SELECT_BG_DEFAULT."""
    v = str((settings or {}).get("highlight_color") or "")
    return v.lower() if _HEX6.match(v) else SELECT_BG_DEFAULT


def apply_highlight(app, color):
    """Make color the selection colour of every live stylesheet naming the colour it replaces (or the default a
    late-built widget still carries), and SELECT_BG for widgets built after; the window stylesheet carries it to
    every other view (apply_global_styles). Never app.setPalette: with WebEngine loaded it crashed the process at
    window close. Returns the number of stylesheets rewritten."""
    global SELECT_BG
    stale = {SELECT_BG, SELECT_BG_DEFAULT} - {color}
    n = 0
    for w in app.allWidgets():
        ss = w.styleSheet()
        if ss and any(s in ss for s in stale):
            for s in stale:
                ss = ss.replace(s, color)
            w.setStyleSheet(ss)
            n += 1
    SELECT_BG = color
    return n


def px_for(key, settings=None):
    """px for one FONT role, clamped to FONT_MIN..FONT_MAX. A corrupt stored
    value renders clamped, never at its literal size."""
    return max(FONT_MIN, min(FONT_MAX, _raw(key, settings, 11)))


def elem_px(key, settings=None):
    """px for one ELEMENT-size key. For the font-coupled roles (button / tab /
    header / tree row) this is a FLOOR, and 0 means no floor - the font decides.
    Final size = max(floor, font + padding + border): Qt computes the right side
    as sizeHint, QSS min-height supplies the left. No auto-scale mode exists
    because max() cannot reach the states a mode would need (decision
    2026-07-15). scrollbar_size carries no glyph, so it is an absolute width."""
    return max(0, min(ELEM_MAX, _raw(key, settings, 0)))


def font_keys():
    """Every font-SIZE role, registry order. The *_font_size suffix is the
    convention all 14 carry; app_font_family and font_unlinked share the group
    and are not sizes."""
    return [k for k in keys_in_group("font") if k.endswith("_font_size")]


def linked_font_keys(settings=None):
    """The roles the global stepper moves. font_unlinked (a list of role names)
    IS the checkbox state - membership, never a parallel boolean, so no flag can
    disagree with a value."""
    unlinked = set((settings or {}).get("font_unlinked") or [])
    return [k for k in font_keys() if k not in unlinked]


def step_fonts(settings, delta):
    """Global +/-: add `delta` px to every LINKED font role. Returns the new
    {key: px} map, or raises ValueError naming the roles that would leave
    FONT_MIN..FONT_MAX. Blocks WHOLE, never partially: one stalled role while its
    peers move destroys the user's relative shape, and the reverse step cannot
    restore it."""
    out, blocked = {}, []
    for k in linked_font_keys(settings):
        v = px_for(k, settings) + delta
        if v < FONT_MIN or v > FONT_MAX:
            blocked.append(k)
        out[k] = v
    if blocked:
        raise ValueError(
            "%d role(s) would leave %d..%d px: %s"
            % (len(blocked), FONT_MIN, FONT_MAX, ", ".join(sorted(blocked))))
    return out


# --- density constants ---
SEC_PAD     = "1px 4px"

# --- sort glyph convention (patch479/481: native indicator dies under ::section QSS) ---
ARROW_ASC, ARROW_DESC = " \u25b4", " \u25be"   # small up/down triangles
def sort_label(text, active, desc):
    return text + ((ARROW_DESC if desc else ARROW_ASC) if active else "")

# --- QSS templates ---
def tree_qss(font_px=None, settings=None):
    """font_px=None reads tree_font_size (1157); pass settings for the LIVE value."""
    if font_px is None:
        font_px = px_for("tree_font_size", settings)
    return (
        "QTreeWidget { background: %s; color: %s; font-size: %dpx; border: none; } "
        "QTreeWidget::item { padding: %s; margin: 1px 0; } "
        "QHeaderView::section { background: %s; color: %s; font-size: %dpx; "
        "border: none; padding: 2px 4px; }"
        % (BG, FG, font_px, SEC_PAD, BG_HEADER, FG_MUTE, font_px))

def hairline(parent=None):
    """True 1px line (QFrame HLine draws 2 - patch481 scar)."""
    s = QWidget(parent)
    s.setFixedHeight(1)
    s.setStyleSheet("background: %s;" % HAIRLINE)
    return s

def section_color():
    """ctx-files/store section headers: grey, not accent (user req 2026-06-11)."""
    return FG_MUTE

def link_button(text, color=LINK, settings=None, px=None):
    """ONE button factory. settings['button_style']: 'text' (default) | 'standard'.
    'standard' variant reserved - sized in the sweep session, NOT here, so the
    current text-only layout cannot break.
    px=None reads button_font_size from settings (1157)."""
    b = QPushButton(text)
    if px is None:
        px = px_for("button_font_size", settings)
    style = (settings or {}).get("button_style", "text")
    if style == "standard":
        # deliberately same skin for now; real chrome lands in sweep session
        pass
    b.setStyleSheet("QPushButton { border: none; background: transparent; "
                    "color: %s; font-size: %dpx; padding: 0px 2px; }" % (color, px))
    b.setCursor(Qt.PointingHandCursor)
    # 1157: a 16px box CLIPS a bigger font. max() is the whole coupling -
    # the floor holds until the font outgrows it, and never shrinks below it.
    b.setFixedHeight(max(16, px + 5))
    return b
