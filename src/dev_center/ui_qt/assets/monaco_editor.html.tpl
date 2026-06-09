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
    window.animateEdit = function(oldText, newText, speed, highlight) {{
    if (speed === undefined) speed = 22;
    if (highlight === undefined) highlight = true;
  if (!window.editor || !window.editor.getModel) return;
  var model = window.editor.getModel();
  if (!model) {{ return; }}
  // patch370: set the new text AUTHORITATIVELY (always correct, matches reload),
  // then glow-decorate the changed span. No incremental applyEdits -> no offset
  // drift, no two-change merge. Diff is for the GLOW RANGE only, never for edits.
  var cur = model.getValue();
  var a = cur, b = newText, i = 0, j = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  while (j < a.length - i && j < b.length - i &&
         a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  // write the full new text in one edit over the whole model range
  var full = model.getFullModelRange();
  model.applyEdits([{{ range: full, text: b }}]);
  // glow span = the inserted middle, mapped through the NOW-CURRENT model
  if (b.length - j > i) {{
    var sp = model.getPositionAt(i);
    var ep = model.getPositionAt(b.length - j);
    var grange = {{ startLineNumber: sp.lineNumber, startColumn: sp.column,
                    endLineNumber: ep.lineNumber, endColumn: ep.column }};
    window.editor.revealRangeInCenterIfOutsideViewport(grange);
    if (!highlight || speed <= 0) {{ return; }}  // patch372: instant / no-glow
    var startOff = i, endOff = b.length - j, span = endOff - startOff;
    var steps = Math.min(24, Math.max(6, Math.floor(span / 8)));
    var deco = [], s = 0;
    function sweep() {{
      if (s > steps) {{
        setTimeout(function() {{ deco = window.editor.deltaDecorations(deco, []); }}, 200);
        return;
      }}
      var headOff = startOff + Math.round(span * (s / steps));
      var hp = model.getPositionAt(headOff);
      var r = {{ startLineNumber: sp.lineNumber, startColumn: sp.column,
                 endLineNumber: hp.lineNumber, endColumn: hp.column }};
      deco = window.editor.deltaDecorations(deco, [{{
        range: r, options: {{ className: 'dc-live-edit', isWholeLine: false }} }}]);
      s++;
      setTimeout(sweep, speed);  // patch372: per-char delay from settings
    }}
    sweep();
  }}
}};
window.setCode = function(code) {{ window.editor.setValue(code); }};
    window.editor.focus();
    console.log("Monaco Editor internal initialization complete.");
}});
</script></body></html>