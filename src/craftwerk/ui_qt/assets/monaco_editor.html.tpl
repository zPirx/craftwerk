<!DOCTYPE html>
<html><head><meta charset="utf-8">
<style>
body, html, #container {{ margin: 0; padding: 0; height: 100%; overflow: hidden; background-color: #0d1117; }}

/* [monaco-polish-v1] kill the overview-ruler space reservation */
.monaco-editor .decorationsOverviewRuler {{
    display: none !important;
    width: 0 !important;
}}
.dc-live-edit {{ background: rgba(255,80,80,0.45);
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
    // an agent edit is ONE undo step: the model is put back to `before` outside the undo stack, then the changed
    // span is replaced with pushEditOperations between two undo stops (model.applyEdits never reaches the stack)
    window.commitAgentEdit = function(before, after) {{
      var model = window.editor.getModel();
      if (!model) return;
      model.applyEdits([{{ range: model.getFullModelRange(), text: before }}]);
      var p = 0, q = 0;
      while (p < before.length && p < after.length && before[p] === after[p]) p++;
      while (q < before.length - p && q < after.length - p &&
             before[before.length - 1 - q] === after[after.length - 1 - q]) q++;
      var st = model.getPositionAt(p), en = model.getPositionAt(before.length - q);
      window.editor.pushUndoStop();
      model.pushEditOperations([], [{{ range: {{ startLineNumber: st.lineNumber, startColumn: st.column,
        endLineNumber: en.lineNumber, endColumn: en.column }}, text: after.slice(p, after.length - q) }}],
        function() {{ return null; }});
      window.editor.pushUndoStop();
    }};
    window.animateEdit = function(oldText, newText, speed, highlight) {{
    if (speed === undefined) speed = 22;
    if (highlight === undefined) highlight = true;
  if (!window.editor || !window.editor.getModel) return;
  var model = window.editor.getModel();
  if (!model) {{ return; }}
  // patch377: cancel any in-flight type loop and SNAP it to final before starting
  // a new edit -> never diff against a half-typed model (the fragment bug).
  if (window._dcTypeTimer) {{ clearTimeout(window._dcTypeTimer); window._dcTypeTimer = null; }}
  if (window._dcTypeFinal !== undefined && window._dcTypeFinal !== null) {{
    window.commitAgentEdit(window._dcTypeOrig, window._dcTypeFinal);
    if (window._dcTypeDeco) {{ window._dcTypeDeco = window.editor.deltaDecorations(window._dcTypeDeco, []); }}
    window._dcTypeFinal = null;
  }}
  // patch370: set the new text AUTHORITATIVELY (always correct, matches reload),
  // then glow-decorate the changed span. No incremental applyEdits -> no offset
  // drift, no two-change merge. Diff is for the GLOW RANGE only, never for edits.
  var cur = model.getValue();
  var a = cur, b = newText, i = 0, j = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  while (j < a.length - i && j < b.length - i &&
         a[a.length - 1 - j] === b[b.length - 1 - j]) j++;
  // patch379: WORD-LEVEL diff -> per-region typewriter, applied BACK-TO-FRONT.
  // Each changed region: delete the old span, then INSERT the new text char-by-char.
  // Going right-to-left means typing into a later region never shifts the char
  // offsets of earlier (not-yet-touched) regions -> no offset drift, no merge.
  function tok(s) {{ return s.match(/\s+|[^\s]+/g) || []; }}
  var A = tok(a), B = tok(b), m = A.length, n = B.length;
  var dp = [];
  for (var x = 0; x <= m; x++) dp.push(new Array(n + 1).fill(0));
  for (var x = m - 1; x >= 0; x--)
    for (var y = n - 1; y >= 0; y--)
      dp[x][y] = (A[x] === B[y]) ? dp[x+1][y+1] + 1 : Math.max(dp[x+1][y], dp[x][y+1]);
  // walk to regions over ORIGINAL char offsets: {{off, del(chars), text}}
  var regions = [], ai = 0, bi = 0, aoff = 0;
  var pd = '', pi = '', roff = 0, inR = false;
  function flush() {{
    if (inR && (pd.length || pi.length)) regions.push({{ off: roff, del: pd.length, text: pi }});
    pd = ''; pi = ''; inR = false;
  }}
  while (ai < m || bi < n) {{
    if (ai < m && bi < n && A[ai] === B[bi]) {{ flush(); aoff += A[ai].length; ai++; bi++; }}
    else if (bi < n && (ai >= m || dp[ai][bi+1] >= dp[ai+1][bi])) {{
      if (!inR) {{ roff = aoff; inR = true; }} pi += B[bi]; bi++;
    }} else if (ai < m) {{
      if (!inR) {{ roff = aoff; inR = true; }} pd += A[ai]; aoff += A[ai].length; ai++;
    }}
  }}
  flush();
  if (speed <= 0 || regions.length === 0) {{
    window.commitAgentEdit(a, b);
    window._dcTypeFinal = null; return;
  }}
  // first delete every region's old span back-to-front (so the model holds the
  // unchanged frame with empty gaps), tracking each gap's offset.
  regions.sort(function(p, q) {{ return q.off - p.off; }});  // descending
  for (var k = 0; k < regions.length; k++) {{
    var rg = regions[k];
    if (rg.del > 0) {{
      var ds = model.getPositionAt(rg.off);
      var de = model.getPositionAt(rg.off + rg.del);
      model.applyEdits([{{ range: {{ startLineNumber: ds.lineNumber, startColumn: ds.column,
        endLineNumber: de.lineNumber, endColumn: de.column }}, text: '' }}]);
    }}
  }}
  // recompute each gap's CURRENT offset (deletions shifted everything after them).
  // Re-derive by diffing model vs frame is overkill; instead recompute live each
  // insert via a marker: insert sequentially from LAST region to FIRST, and for the
  // insertion point use the region offset adjusted by deletions of LATER regions
  // already removed. Simplest correct approach: re-find offsets bottom-up.
  // Build cumulative deletion shift for offsets to the LEFT of each region.
  var asc = regions.slice().sort(function(p, q) {{ return p.off - q.off; }});
  // after all deletions, a region at original off O sits at O minus the total
  // deleted chars strictly before O.
  var delBefore = 0, liveOff = [];
  for (var k = 0; k < asc.length; k++) {{
    liveOff.push(asc[k].off - delBefore);
    delBefore += asc[k].del;
  }}
  // type insertions back-to-front so earlier liveOffs stay valid.
  var order = [];
  for (var k = asc.length - 1; k >= 0; k--) order.push(k);
  var oi = 0, typed = 0, deco = []; window._dcTypeDeco = deco;
  if (window._dcTypeTimer) {{ clearTimeout(window._dcTypeTimer); window._dcTypeTimer = null; }}
  window._dcTypeFinal = b;
  window._dcTypeOrig = a;
  function type() {{
    if (oi >= order.length) {{
      window._dcTypeTimer = null; window._dcTypeFinal = null;
      window.commitAgentEdit(a, b);
      setTimeout(function() {{ deco = window.editor.deltaDecorations(deco, []); window._dcTypeDeco = null; }}, 250);
      return;
    }}
    var idx = order[oi], reg = asc[idx], txt = reg.text, base = liveOff[idx];
    if (typed >= txt.length) {{ oi++; typed = 0; window._dcTypeTimer = setTimeout(type, speed); return; }}
    var ins = model.getPositionAt(base + typed);
    model.applyEdits([{{ range: {{ startLineNumber: ins.lineNumber, startColumn: ins.column,
      endLineNumber: ins.lineNumber, endColumn: ins.column }}, text: txt.charAt(typed) }}]);
    typed++;
    var sp = model.getPositionAt(base);
    var hp = model.getPositionAt(base + typed);
    window.editor.revealRangeInCenterIfOutsideViewport({{
      startLineNumber: hp.lineNumber, startColumn: hp.column,
      endLineNumber: hp.lineNumber, endColumn: hp.column }});
    if (highlight) {{
      deco = window.editor.deltaDecorations(deco, [{{
        range: {{ startLineNumber: sp.lineNumber, startColumn: sp.column,
          endLineNumber: hp.lineNumber, endColumn: hp.column }},
        options: {{ className: 'dc-live-edit', isWholeLine: false }} }}]);
      window._dcTypeDeco = deco;
    }}
    window._dcTypeTimer = setTimeout(type, speed);
  }}
  type();
}};
window.setCode = function(code) {{ window.editor.setValue(code); }};
    window.editor.focus();
    console.log("Monaco Editor internal initialization complete.");
}});
</script></body></html>