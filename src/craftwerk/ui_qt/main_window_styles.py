"""Global stylesheet application for the main window.

Extracted from main_window.py in patch 14. apply_global_styles is a
free function taking the window instance; it reads window.app_config
and the various panels exactly as the original method did via window.
Kept as a function (not a class) because it's a single stateless
operation over the window's existing widgets.
"""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication
from craftwerk.ui_qt.shared import theme

def apply_global_styles(window):
    f_fam = window.app_config.settings.get("app_font_family", "DejaVu Sans")
    s_ui = window.app_config.settings.get("ui_font_size", 11)
    s_titles = window.app_config.settings.get("titles_font_size", 10)
    s_tabs = window.app_config.settings.get("tabs_font_size", 11)
    s_drop = window.app_config.settings.get("dropdown_font_size", 11)
    s_tree = window.app_config.settings.get("tree_font_size", 11)
    s_chat = window.app_config.settings.get("chat_font_size", 13)
    s_in = window.app_config.settings.get("input_font_size", 12)
    s_term = window.app_config.settings.get("term_font_size", 13)
    s_btn = window.app_config.settings.get("button_font_size", 11)
    s_chk = window.app_config.settings.get("checkbox_font_size", 11)

    app = QApplication.instance()
    if app: app.setFont(QFont(f_fam, s_ui))

    window.setStyleSheet(f"""
        QMainWindow {{ background-color: {theme.BG_DEEP}; color: {theme.EDITOR_FG}; font-family: '{f_fam}'; font-size: {s_ui}px; }}
        QToolTip {{ /* [polish-r3-tooltip] */
            background-color: {theme.EDITOR_BG};
            color: {theme.EDITOR_FG};
            border: 1px solid {theme.HAIRLINE};
            padding: 4px 8px;
            font-size: 11px;
        }}
        QWidget {{ font-family: '{f_fam}'; font-size: {s_ui}px; }}
        QDockWidget {{ border: 1px solid {theme.HAIRLINE}; }}
        QDockWidget::title {{ background: {theme.EDITOR_BG}; padding: 0px 6px; color: {theme.EDITOR_FG}; font-weight: bold; font-size: {s_titles}px; }}
        QTabBar {{ font-weight: bold; font-size: {s_tabs}px; }}
        QTabBar::tab {{ background: {theme.EDITOR_BG}; color: {theme.FG_MUTE}; padding: 2px 12px; border: 1px solid {theme.HAIRLINE}; font-weight: bold; font-size: {s_tabs}px; }}
        QTabBar::tab:selected {{ background: {theme.BG_DEEP}; color: {theme.LINK_ALT}; border-bottom: none; border-top: 2px solid {theme.LINK_ALT}; }}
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
    """)

    # Instant Effect Applications
    if hasattr(window, 'workspace'):
        s_ed = window.app_config.settings.get('editor_font_size', 13)
        if hasattr(window.workspace, 'editor_native'):
            window.workspace.editor_native.setStyleSheet(f"font-family: 'DejaVu Sans Mono', monospace; font-size: {s_ed}px; background-color: {theme.BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE};")
        if hasattr(window.workspace, 'editor_monaco'):
            window.workspace.editor_monaco.page().runJavaScript(f"if(window.editor) window.editor.updateOptions({{fontSize: {s_ed}}});")
        if hasattr(window, 'diff_panel') and hasattr(window.diff_panel, 'editor'):
            window.diff_panel.editor.page().runJavaScript(f"if(window.editor) window.editor.updateOptions({{fontSize: {s_ed}}});")

    if hasattr(window, 'chat_panel'):
        lines = window.app_config.settings.get("chat_input_lines", 3)
        window.chat_panel.input_box.setFixedHeight(max(30, (lines * (s_in + 6)) + 12))
        window.chat_panel.input_box.setStyleSheet(f"background-color: {theme.EDITOR_BG}; border: 1px solid {theme.HAIRLINE}; border-radius: 4px; font-size: {s_in}px;")
        if getattr(window.chat_panel, 'web_view', None):
            window.chat_panel.web_view.page().runJavaScript(f"document.body.style.fontSize = '{s_chat}px';")

    if hasattr(window, "settings_panel"):
        s_set = window.app_config.settings.get("settings_font_size", 11)
        window.settings_panel.setStyleSheet(
            window.settings_panel.styleSheet() +
            f" QLabel {{ font-size: {s_set}px; }} "
            f" QCheckBox {{ font-size: {s_set}px; }} "
            f" QPushButton {{ font-size: {s_set}px; }} "
            f" QSpinBox {{ font-size: {s_set}px; }} "
            f" QComboBox {{ font-size: {s_set}px; }}"
        )

    if hasattr(window, 'logs_panel'):
        dim = bool(window.app_config.settings.get("dim_terminal_font", False))
        # Off = normal foreground matching the rest of the UI (EDITOR_FG).
        # On  = a hair darker (#a0a8b0) — clearly different but not muddy.
        color = "#a0a8b0" if dim else theme.EDITOR_FG
        for pane in window.logs_panel.panes:
            pane.text.setStyleSheet(f"font-family: 'DejaVu Sans Mono', monospace; background: {theme.BG}; color: {color}; font-size: {s_term}px;")

    if hasattr(window, "terminal_panel") and hasattr(window.terminal_panel, "input_view"):
        window.terminal_panel.input_view.setMinimumHeight(max(60, int(s_term) * 3 + 12))
        window.terminal_panel.input_view.setStyleSheet(f"background: {theme.BG}; color: {theme.EDITOR_FG}; border: 1px solid {theme.HAIRLINE}; border-radius: 3px; font-family: 'DejaVu Sans Mono', monospace; font-size: {s_term}px;")

    if hasattr(window, "_title_bars"):
        from PySide6.QtWidgets import QLabel
        for bar in window._title_bars:
            for lbl in bar.findChildren(QLabel):
                lbl.setStyleSheet(f"color: {theme.FG_MUTE}; font-weight: bold; font-size: {s_titles}px;")
