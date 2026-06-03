<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body, html, #container {{ margin: 0; padding: 0; height: 100%; overflow: hidden; background-color: #0d1117; }}

/* [monaco-polish-v1] kill the overview-ruler space reservation */
.monaco-editor .decorationsOverviewRuler {{
    display: none !important;
    width: 0 !important;
}}
.monaco-editor .minimap {{
    border-left: none !important;
}}
/* Hide every shadow variant so the minimap sits flush against the code */
.monaco-scrollable-element > .shadow,
.monaco-editor .minimap-shadow-visible,
.monaco-editor .minimap-shadow-hidden {{
    display: none !important;
    box-shadow: none !important;
}}
/* Dark scrollbars */
.monaco-scrollable-element > .scrollbar > .slider {{
    background: #2d2d2d !important;
    border-radius: 4px !important;
}}
.monaco-scrollable-element > .scrollbar > .slider:hover {{ background: #3d3d3d !important; }}
.monaco-scrollable-element > .scrollbar > .slider.active {{ background: #4d4d4d !important; }}
.monaco-scrollable-element > .scrollbar {{ background: #0d1117 !important; }}
</style>
<script src="{base_url}/vs/loader.js"></script></head><body>
<div id="container"></div>
<script>
require.config({{ paths: {{ 'vs': '{base_url}/vs' }} }});
require(['vs/editor/editor.main'], function() {{
    monaco.editor.defineTheme('github-dark', {{
        base: 'vs-dark', inherit: true, rules: [],
        colors: {{ 'editor.background': '#0d1117' }}
    }});
    window.editor = monaco.editor.create(document.getElementById('container'), {{
        value: '',
        language: 'python',
        theme: 'github-dark',
        automaticLayout: true,
        minimap: {{ enabled: {minimap_initial} }},
        fontSize: {font_size},
        wordWrap: {wrap_initial},
        scrollBeyondLastLine: true,
        renderOverviewRuler: false,
        overviewRulerBorder: false,
        overviewRulerLanes: 0,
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
    window.getCode = function() {{ return window.editor.getValue(); }};
    window.setCode = function(code) {{ window.editor.setValue(code); }};
    window.editor.focus();
    console.log("Monaco Editor internal initialization complete.");
}});
</script></body></html>