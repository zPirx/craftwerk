<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body, html, #container {{ margin: 0; padding: 0; height: 100%; overflow: hidden; background-color: #0d1117; }}

/* Kill every .shadow element under the diff editor's nested scrollable areas */
.monaco-scrollable-element > .shadow,
.monaco-diff-editor .shadow,
.monaco-diff-editor .monaco-scrollable-element > .shadow,
.monaco-editor .minimap-shadow-visible,
.monaco-editor .minimap-shadow-hidden,
.monaco-diff-editor .minimap-shadow-visible,
.monaco-diff-editor .minimap-shadow-hidden {{
    display: none !important;
    box-shadow: none !important;
}}
.monaco-editor .minimap,
.monaco-diff-editor .minimap {{
    border-left: none !important;
}}

/* When the Diff Map is active, hide the vertical scrollbar SAFELY to prevent JS crashes */
body.show-diff-map .monaco-scrollable-element > .scrollbar.vertical {{
    opacity: 0 !important;
    pointer-events: none !important;
}}

/* Dark scrollbars (fixes the horizontal overlap issue, and styles the vertical one when Diff Map is off) */
.monaco-scrollable-element > .scrollbar > .slider {{ background: #2d2d2d !important; border-radius: 4px !important; }}
.monaco-scrollable-element > .scrollbar > .slider:hover {{ background: #3d3d3d !important; }}
.monaco-scrollable-element > .scrollbar > .slider.active {{ background: #4d4d4d !important; }}
.monaco-scrollable-element > .scrollbar {{ background: #0d1117 !important; }}
</style>
<script src="{base_url}/vs/loader.js"></script></head><body class="{body_classes}">
<div id="container"></div>
<script>
require.config({{ paths: {{ 'vs': '{base_url}/vs' }} }});
require(['vs/editor/editor.main'], function() {{
    monaco.editor.defineTheme('github-dark', {{
        base: 'vs-dark', inherit: true, rules: [],
        colors: {{ 'editor.background': '#0d1117' }}
    }});
    window.editor = monaco.editor.createDiffEditor(document.getElementById('container'), {{
        theme: 'github-dark',
        automaticLayout: true,
        readOnly: true,
        renderSideBySide: true,
        originalEditable: false,
        renderOverviewRuler: {overview_initial},
        overviewRulerBorder: false,
        overviewRulerLanes: 2,
        scrollBeyondLastLine: false,
        wordWrap: {wrap_initial},
        minimap: {{ enabled: {minimap_initial} }},
        fontSize: {font_size},
        scrollbar: {{
            vertical: 'visible',
            horizontal: 'visible',
            verticalScrollbarSize: 12,
            horizontalScrollbarSize: 12,
            useShadows: false,
            verticalSliderSize: 12,
            horizontalSliderSize: 12
        }}
    }});
    window.setDiff = function(orig, mod, lang) {{
        window.editor.setModel({{
            original: monaco.editor.createModel(orig, lang),
            modified: monaco.editor.createModel(mod, lang)
        }});
    }};
}});
</script></body></html>