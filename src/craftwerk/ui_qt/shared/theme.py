"""ONE theming home (patch484). Pure: constants + QSS strings + widget
factories reading settings dicts. No store, no controller, no project_path."""
from PySide6.QtWidgets import QPushButton, QWidget, QLabel
from PySide6.QtCore import Qt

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
SELECT_BG     = "#094771"   # list-item selection background
GOOD_DIM      = "#2d4a32"   # success disabled/dim
BAD_DIM       = "#4a2d2d"   # danger disabled/dim
LINK_PRESSED  = "#56aef7"   # link pressed
WARN_HOVER    = "#f0b429"   # warning hover
FG_DIM        = "#484f58"   # dim control text (near-dup audit: step 5)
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


def btn_qss(role, px=10):
    """Filled rounded button QSS by role. The step-4 factory seam - style comes
    from tokens, size tiers stay qtflex's job (never setFixedWidth a bar member)."""
    fg, hover = _BTN_ROLES[role]
    return (
        f"QPushButton {{ color: {fg}; background: {BG_RAISED}; "
        f"border: 1px solid {HAIRLINE}; border-radius: 6px; "
        f"padding: 3px 10px; font-weight: bold; font-size: {px}px; }} "
        f"QPushButton:hover {{ background: {hover}; color: {EDITOR_FG}; }}"
    )

# --- density constants ---
ROW_H       = 18          # probe484: QTreeWidget floor with 16px buttons
SEC_PAD     = "1px 4px"

# --- sort glyph convention (patch479/481: native indicator dies under ::section QSS) ---
ARROW_ASC, ARROW_DESC = " \u25b4", " \u25be"   # small up/down triangles
def sort_label(text, active, desc):
    return text + ((ARROW_DESC if desc else ARROW_ASC) if active else "")

# --- QSS templates ---
def tree_qss(font_px=11):
    return (
        "QTreeWidget { background: %s; color: %s; font-size: %dpx; border: none; } "
        "QTreeWidget::item { padding: %s; margin: 1px 0; } "
        "QHeaderView::section { background: %s; color: %s; font-size: %dpx; "
        "border: none; padding: 2px 4px; }"
        % (BG, FG, font_px, SEC_PAD, BG_HEADER, FG_MUTE, font_px))

def sortbar_qss():
    return ("QPushButton { border: none; background: transparent; color: %s; "
            "font-size: 10px; text-align: left; padding: 2px 4px; }"
            % FG_MUTE)

def title_qss(px=12):
    return "color: %s; font-size: %dpx; font-weight: 600;" % (FG, px)

def hairline(parent=None):
    """True 1px line (QFrame HLine draws 2 - patch481 scar)."""
    s = QWidget(parent)
    s.setFixedHeight(1)
    s.setStyleSheet("background: %s;" % HAIRLINE)
    return s

def section_color():
    """ctx-files/store section headers: grey, not accent (user req 2026-06-11)."""
    return FG_MUTE

def link_button(text, color=LINK, settings=None, px=10):
    """ONE button factory. settings['button_style']: 'text' (default) | 'standard'.
    'standard' variant reserved - sized in the sweep session, NOT here, so the
    current text-only layout cannot break."""
    b = QPushButton(text)
    style = (settings or {}).get("button_style", "text")
    if style == "standard":
        # deliberately same skin for now; real chrome lands in sweep session
        pass
    b.setStyleSheet("QPushButton { border: none; background: transparent; "
                    "color: %s; font-size: %dpx; padding: 0px 2px; }" % (color, px))
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(16)
    return b
