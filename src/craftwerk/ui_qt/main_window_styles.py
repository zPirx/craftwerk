"""Global stylesheet application for the main window.

apply_global_styles is a free function taking the window instance; it reads window.app_config and the panels.
A function rather than a class, since it is one stateless pass over the window's widgets.
"""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from craftwerk.ui_qt.shared import theme


def elem_qss(settings):
    """Min-height floors for the four font-coupled element roles (0 = no floor, the font decides) and the
    scrollbar width; appended LAST in the window stylesheet, since a later rule of equal specificity wins."""
    rules = []
    for key, selector in (
        ("button_size", "QPushButton"),
        ("tab_size", "QTabBar::tab"),
        ("header_size", "QHeaderView::section"),
        ("tree_row_size", "QTreeView::item, QListView::item"),
    ):
        px = theme.elem_px(key, settings)
        if px:
            rules.append(f"{selector} {{ min-height: {px}px; }}")
    sb = theme.elem_px("scrollbar_size", settings) or 9
    rules.append(f"QScrollBar:vertical {{ width: {sb}px; }} QScrollBar:horizontal {{ height: {sb}px; }}")
    rules.append(f"QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{ border-radius: {sb // 2}px; }}")
    return "\n".join(rules)


def apply_global_styles(window):
    # every px resolves through theme.px_for -> agentkern.config _REGISTRY.
    # The inline .get(key, N) defaults here were a SECOND defaults home and had
    # already drifted from the registry (titles 10/11, chat 13/11, input 12/11,
    # term 13/9, editor 13/11) - invisible only because the user's values are
    # stored. px_for also CLAMPS, so a corrupt value renders bounded.
    _s = window.app_config.settings
    f_fam = _s.get("app_font_family") or "DejaVu Sans"
    s_ui = theme.px_for("ui_font_size", _s)
    s_titles = theme.px_for("titles_font_size", _s)
    s_tabs = theme.px_for("tabs_font_size", _s)
    _tab_style = _s.get("tab_style", "flat")
    _tab_qss = theme.tab_qss(_tab_style, s_tabs)
    s_drop = theme.px_for("dropdown_font_size", _s)
    s_tree = theme.px_for("tree_font_size", _s)
    s_chat = theme.px_for("chat_font_size", _s)
    s_in = theme.px_for("input_font_size", _s)
    s_term = theme.px_for("term_font_size", _s)
    s_btn = theme.px_for("button_font_size", _s)
    s_chk = theme.px_for("checkbox_font_size", _s)

    app = QApplication.instance()
    if app:
        # ONE unit. QFont(fam, N) sets N POINTS; every QSS rule below sets
        # N PIXELS. 11pt = 14.7px at 96dpi, so one spinner meant two sizes - the
        # QSS number won where it reached, the point size everywhere else
        # (menus, dialogs, the project picker). Pixels, once.
        _appf = QFont(f_fam)
        _appf.setPixelSize(s_ui)
        app.setFont(_appf)

    window.setStyleSheet(f"""
        QMainWindow {{ background-color: {theme.BG_DEEP}; color: {theme.EDITOR_FG}; font-family: '{f_fam}'; font-size: {s_ui}px; }}
        QToolTip {{ /* [polish-r3-tooltip] */
            background-color: {theme.EDITOR_BG};
            color: {theme.EDITOR_FG};
            border: 1px solid {theme.HAIRLINE};
            padding: 4px 8px;
            font-size: {s_ui}px;
        }}
        QWidget {{ font-family: '{f_fam}'; font-size: {s_ui}px; }}
        QDockWidget {{ border: 1px solid {theme.HAIRLINE}; }}
        QDockWidget::title {{ background: {theme.EDITOR_BG}; padding: 0px 6px; color: {theme.EDITOR_FG}; font-weight: bold; font-size: {s_titles}px; }}
        {_tab_qss}
        QToolBar {{ background: {theme.EDITOR_BG}; border-bottom: 1px solid {theme.HAIRLINE}; padding: 2px; }}
        QPushButton {{ background: transparent; border: none; color: {theme.LINK_ALT}; text-align: center; padding: 2px; font-weight: bold; font-size: {s_btn}px; }}
        QPushButton:hover {{ color: {theme.HIGHLIGHT}; text-decoration: none; }}
        QCheckBox {{ font-size: {s_chk}px; }}
        QCheckBox:hover {{ color: {theme.LINK_ALT}; }}
        QComboBox {{ font-size: {s_drop}px; }}
        QTreeView {{ font-size: {s_tree}px; }}
        QListWidget {{ font-size: {s_tree}px; }}
        QTabBar::tab:!selected {{ border-top: 2px solid transparent; }}
        QDockWidget::title {{ border-top: 0px; }}

        /* ── Universal button feedback (hotfix3) ────────────────
           Applies to every QPushButton that doesn't override its
           own :hover / :pressed rule via setStyleSheet.

           Strategy: don't pick a single color. Push the foreground
           toward white on hover (looks right for blue/grey/dim) and
           nudge the padding on press for tactile feedback. Buttons
           that set their own :hover keep their behavior — per-widget
           stylesheets win on specificity. */
        QPushButton:hover {{ color: {theme.FG_BRIGHT}; }}
        QPushButton:pressed {{ padding-top: 3px; padding-bottom: 1px; }}
        QPushButton:disabled {{ color: {theme.FG_DISABLED}; }}

        QCheckBox:hover {{ color: {theme.FG_BRIGHT}; }}

        /* patch464: ONE dark scrollbar template. Light-bg panels override locally. */
        QScrollBar:vertical {{ background: transparent; width: 9px; margin: 0px; }}
        QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 0px; }}
        QScrollBar::handle:vertical {{ background: {theme.SCROLL}; min-height: 24px; border-radius: 4px; }}
        QScrollBar::handle:horizontal {{ background: {theme.SCROLL}; min-width: 24px; border-radius: 4px; }}
        QScrollBar::handle:vertical:hover, QScrollBar::handle:horizontal:hover {{ background: {theme.SCROLL_HOVER}; }}
        QScrollBar::add-line, QScrollBar::sub-line {{ height: 0px; width: 0px; background: none; }}
        QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
        {elem_qss(_s)}
        QAbstractItemView, QLineEdit, QPlainTextEdit, QTextEdit {{
            selection-background-color: {theme.highlight_color(_s)}; }}
    """)
    if app:
        theme.apply_highlight(app, theme.highlight_color(_s))

    # Instant Effect Applications
    if hasattr(window, "workspace"):
        s_ed = theme.px_for("editor_font_size", window.app_config.settings)
        if hasattr(window.workspace, "editor_native"):
            window.workspace.editor_native.setStyleSheet(
                f"font-family: 'DejaVu Sans Mono', monospace; font-size: {s_ed}px; background-color: {theme.BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};"
            )
        if hasattr(window.workspace, "editor_monaco"):
            window.workspace.editor_monaco.page().runJavaScript(
                f"if(window.editor) window.editor.updateOptions({{fontSize: {s_ed}}});"
            )
        if hasattr(window, "diff_panel") and hasattr(window.diff_panel, "editor"):
            window.diff_panel.editor.page().runJavaScript(
                f"if(window.editor) window.editor.updateOptions({{fontSize: {s_ed}}});"
            )

    if hasattr(window, "chat_panel"):
        lines = window.app_config.settings.get("chat_input_lines", 3)
        window.chat_panel.input_box.setFixedHeight(max(30, (lines * (s_in + 6)) + 12))
        window.chat_panel.input_box.setStyleSheet(
            f"background-color: {theme.EDITOR_BG}; border: 1px solid {theme.HAIRLINE}; border-radius: 4px; font-size: {s_in}px;"
        )
        if getattr(window.chat_panel, "web_view", None):
            window.chat_panel.web_view.page().runJavaScript(f"document.body.style.fontSize = '{s_chat}px';")

    # the settings_font_size override block lived here. It APPENDED onto
    # the panel's own stylesheet (which is empty - SettingsPanel never sets one),
    # so it never cleared: 5 more rules per apply_global_styles call, and the
    # startup storm calls it ~20x. Settings now reads the same role tokens as
    # every other panel.

    if hasattr(window, "logs_panel"):
        dim = bool(window.app_config.settings.get("dim_terminal_font", False))
        # Off = normal foreground matching the rest of the UI (EDITOR_FG).
        # On  = a hair darker (theme.FG_TERM_DIM) — clearly different but not muddy.
        color = theme.FG_TERM_DIM if dim else theme.EDITOR_FG
        for pane in window.logs_panel.panes:
            pane.text.setStyleSheet(
                f"font-family: 'DejaVu Sans Mono', monospace; background: {theme.BG}; color: {color}; font-size: {s_term}px;"
            )

    if hasattr(window, "terminal_panel") and hasattr(window.terminal_panel, "input_view"):
        window.terminal_panel.input_view.setMinimumHeight(max(60, int(s_term) * 3 + 12))
        window.terminal_panel.input_view.setStyleSheet(
            f"background: {theme.BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; font-family: 'DejaVu Sans Mono', monospace; font-size: {s_term}px;"
        )

    if hasattr(window, "_title_bars"):
        from PySide6.QtWidgets import QLabel

        for bar in window._title_bars:
            for lbl in bar.findChildren(QLabel):
                lbl.setStyleSheet(f"color: {theme.FG_MUTE}; font-weight: bold; font-size: {s_titles}px;")
