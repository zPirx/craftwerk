<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body, html, #container {{ margin: 0; padding: 0; height: 100%; overflow: hidden; background-color: #0d1117; }}

/* [monaco-polish-v1] kill the overview-ruler space reservation */
.monaco-editor .decorationsOverviewRuler {{
    display: none !important;
    width: 0 !important;
}}
.dc-live-edit {{ background: rgba(88,166,255,0.28);
  transition: background 0.4s ease-out; border-radius: 2px; }}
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
    window.animateEdit = function(oldText, newText) {{
  if (!window.editor || !window.editor.getModel) return;
  var model = window.editor.getModel();
  if (!model) {{ return; }}
  // cheap char-level diff -> common prefix/suffix, animate the middle span
  var a = oldText, b = newText, i = 0, j = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  while (j < a.length - i && j < b.length - i &&
         a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  var insert = b.substring(i, b.length - j);
  var startPos = model.getPositionAt(i);
  var endPos = model.getPositionAt(a.length - j);
  var range = {{ startLineNumber: startPos.lineNumber, startColumn: startPos.column,
                 endLineNumber: endPos.lineNumber, endColumn: endPos.column }};
  // glow decoration on the changing span
  var deco = window.editor.deltaDecorations([], [{{
    range: range, options: {{ className: 'dc-live-edit', isWholeLine: false }} }}]);
  // stagger the insertion char-by-char so it reads as live typing
  var chars = insert.split(''), k = 0, line = startPos.lineNumber, col = startPos.column;
  model.applyEdits([{{ range: range, text: '' }}]);  // clear the old span first
  function step() {{
    if (k >= chars.length) {{
      setTimeout(function() {{ window.editor.deltaDecorations(deco, []); }}, 220);
      return;
    }}
    var burst = Math.min(3 + Math.floor(Math.random() * 3), chars.length - k);
    var chunk = chars.slice(k, k + burst).join('');
    model.applyEdits([{{ range: {{ startLineNumber: line, startColumn: col,
      endLineNumber: line, endColumn: col }}, text: chunk }}]);
    for (var c = 0; c < chunk.length; c++) {{
      if (chunk[c] === '\n') {{ line++; col = 1; }} else {{ col++; }}
    }}
    k += burst;
    setTimeout(step, 14 + Math.random() * 22);
  }}
  step();
}};
window.setCode = function(code) {{ window.editor.setValue(code); }};
    window.editor.focus();
    console.log("Monaco Editor internal initialization complete.");
}});
</script></body></html>