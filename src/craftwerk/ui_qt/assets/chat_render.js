/* chat_render.js — Craftwerk chat render layer (patch 116).
 *
 * Extracted from index.html's inline <script> (Slice 0 of the render-layer
 * cleanup). Concerns moved here: assistant/user/think/tool/batch/compaction
 * rendering, the fold-expand redirect, header instrumentation, transcript
 * builders, the two click routers (compaction bar + hover-menu/code-block).
 *
 * STAYS in index.html: the QWebChannel bridge (_bridgeCall/initChannel) and
 * the scroll/autofollow subsystem (forceScrollBottom et al.) — self-contained,
 * stable, not the churn source. This module CALLS window.forceScrollBottom and
 * window._bridgeCall; it does not own them.
 *
 * KEY STRUCTURAL CHANGES vs the inline version (all behavior-preserving):
 *  - Fold/render state is MODULE-CLOSURE-LOCAL (see `S` below), not window.*.
 *    The window.* FUNCTIONS Python calls are unchanged, so the Python side
 *    (agent_controller.py, chat.py) needs no edits.
 *  - ONE _foldHost() rule decides where every new top-level container goes.
 *  - .fold-controls / .folded-area are built with the correct single scroll
 *    parent (.compaction-body) from creation — structural sticky fix.
 *  - renderEvent(type, data) is the single documented dispatch seam; the
 *    legacy window.* hooks delegate through it. (Self-check/trace next session.)
 */
(function () {
  "use strict";

  /* patch118: resident subsystems (libs/bridge/scroll) */

  // ── lib availability detection (markdown/highlight gate) ─────────────────
  window._hasMarked = (typeof marked !== 'undefined' && marked.parse);
  // 1038: marked emits \n text nodes between blocks; in the summary container
  // they render as one lineHeight of phantom gap (jseval-diagnosed 2026-07-09).
  window._cwStripWsNodes = function(root) {
    try {
      var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
      var kill = [];
      while (w.nextNode()) {
        var n = w.currentNode;
        if (!/\S/.test(n.textContent) && n.parentNode &&
            /^(DIV|UL|OL|BLOCKQUOTE|TABLE)$/.test(n.parentNode.nodeName)) {
          kill.push(n);
        }
      }
      for (var i = 0; i < kill.length; i++) kill[i].remove();
    } catch (e) { /* cosmetic only - never break render */ }
  };
  window._hasHljs   = (typeof hljs   !== 'undefined' && hljs.highlightElement);
  if (!window._hasMarked || !window._hasHljs) {
    var _warn = document.createElement('div');
    _warn.className = 'lib-warning';
    _warn.innerHTML = '\u26a0 Chat libraries not bundled locally. Markdown rendering disabled.';
    var _chatEl = document.getElementById('chat');
    if (_chatEl) _chatEl.appendChild(_warn);
  }

  // ── scroll / autofollow subsystem ────────────────────────────────────────
  var BOTTOM_THRESHOLD = 50;
  window._autoFollowEnabled = true;
  window._followBottom = true;
  var _lastScrollY = window.scrollY || window.pageYOffset || 0;

  var _scrollAnchor = document.createElement('div');
  _scrollAnchor.id = "chat-bottom-anchor";
  _scrollAnchor.style.height = "1px";
  document.body.appendChild(_scrollAnchor);

  function _isAtBottom() {
    var scrollY = window.scrollY || window.pageYOffset || document.documentElement.scrollTop;
    var clientH = window.innerHeight || document.documentElement.clientHeight;
    var scrollH = Math.max(document.body.scrollHeight, document.documentElement.scrollHeight);
    return (scrollH - (scrollY + clientH)) <= BOTTOM_THRESHOLD;
  }
  function _scrollToBottom() {
    if (!window._autoFollowEnabled || !window._followBottom) return;
    if (S.foldRedirect || Date.now() < (window._scrollLock813 || 0)) return;  // patch813
    requestAnimationFrame(function () { _scrollAnchor.scrollIntoView(false); });
  }
  var _chatForObserver = document.getElementById('chat');
  if (_chatForObserver) {
    // patch286: COALESCE auto-scroll. The observer fired _scrollToBottom on
    // EVERY mutation (childList+subtree+characterData) -> during a skill's tool
    // burst, hundreds of mutations/sec each forced a layout/scrollIntoView ->
    // the UI froze while tools ran (the stutter). Now one rAF-debounced scroll
    // per frame regardless of mutation count. Same follow behavior.
    var _scrollPending = false;
    var _observer = new MutationObserver(function () {
      if (!window._autoFollowEnabled || !window._followBottom) return;
      if (_scrollPending) return;
      _scrollPending = true;
      requestAnimationFrame(function () {
        _scrollPending = false;
        if (window._autoFollowEnabled && window._followBottom) {
          if (!S.foldRedirect && Date.now() >= (window._scrollLock813 || 0))  // patch813
            _scrollAnchor.scrollIntoView(false);
        }
      });
    });
    _observer.observe(_chatForObserver, { childList: true, subtree: true, characterData: true });
  }
  window.addEventListener('scroll', function () {
    var currentScrollY = window.scrollY || window.pageYOffset || 0;
    var delta = currentScrollY - _lastScrollY;
    _lastScrollY = currentScrollY;
    var atBottom = _isAtBottom();
    if (atBottom) window._followBottom = true;
    else if (delta < 0 && !atBottom) window._followBottom = false;
  }, { passive: true });
  window.forceScrollBottom = function () {
    window._followBottom = true;
    _scrollToBottom();
  };
  window.setAutoExpand = function (v) { window._autoFollowEnabled = !!v; };

  // ── QWebChannel bridge (ready-gated, queued — anti-silence) ──────────────
  window._channelReady = false;
  window._channelQueue = [];
  window._bridge = null;
  window._bridgeCall = function (method, args) {
    if (window._channelReady && window._bridge) {
      console.log('[bridge] CALL ' + method + ' (ready)');
      try { window._bridge[method].apply(window._bridge, args || []); }
      catch (e) { console.error('bridge call failed', method, e); }
    } else {
      console.warn('[bridge] QUEUED ' + method + ' (not ready yet)');
      window._channelQueue.push([method, args || []]);
    }
  };
  (function initChannel() {
    function bind(channel) {
      window._bridge = channel.objects.craftwerk;
      /* 1058: durable copy-mode from app_config (async; overrides the localStorage guess) */
      try { window._bridge.get_ui_pref('copy_mode', function (v) {
        if (v === 'all' || v === 'visible') {
          window._copyMode = v;
          document.querySelectorAll('.act-copymode').forEach(function (x) { x.innerText = 'Mode: ' + v; });
        }
      }); } catch (e) {}
      window._channelReady = true;
      var q = window._channelQueue; window._channelQueue = [];
      console.log('[bridge] BOUND; draining ' + q.length + ' queued call(s); '
        + 'craftwerk=' + (window._bridge ? 'present' : 'MISSING'));
      q.forEach(function (c) { window._bridgeCall(c[0], c[1]); });
    }
    try {
      if (typeof QWebChannel === 'undefined' || typeof qt === 'undefined' || !qt.webChannelTransport) {
        if (!window._chanWaitLogged) {
          console.warn('[bridge] waiting for transport ('
            + 'QWebChannel=' + (typeof QWebChannel) + ', '
            + 'qt=' + (typeof qt) + ', '
            + 'transport=' + (typeof qt !== 'undefined' && qt.webChannelTransport ? 'yes' : 'no') + ')');
          window._chanWaitLogged = true;
        }
        return setTimeout(initChannel, 50);
      }
      console.log('[bridge] transport present; constructing QWebChannel');
      new QWebChannel(qt.webChannelTransport, bind);
    } catch (e) {
      console.error('QWebChannel init error', e);
      setTimeout(initChannel, 100);
    }
  })();


  // ── module-closure render state (was scattered window.* globals) ─────────
  const S = {
    assistantDiv: null,
    content: "",
    thinkDiv: null,
    thinkBody: null,
    batchDiv: null,
    compactionDiv: null,
    foldTarget: null,
    foldRedirect: false,
    pendingAssistantId: null,
    lastThinkTokens: undefined,
    outPrev: true,
  };
  const toolData = {};
  const _instr = {}; // id -> { t0, iv, tokSpan, timeSpan, spin }

  // ── patch119: render trace + self-check state ───────────────────────────
  // Permanent, default-OFF. window._setRenderTrace(true) turns it on; the
  // single renderEvent dispatch point (below) logs each event + data shape.
  let _renderTrace = false;
  function _setRenderTrace(on) { _renderTrace = !!on; }
  function _shape(d) {
    if (d == null) return String(d);
    if (typeof d !== 'object') return typeof d + ':' + String(d).slice(0, 40);
    try { return '{' + Object.keys(d).join(',') + '}'; } catch (e) { return '[obj]'; }
  }

  // window._renderSelfCheck() — assert render invariants. Returns an array of
  // violation strings (empty == clean) and logs each via console.error so it
  // reaches the System Log through ChatPage.javaScriptConsoleMessage. This is
  // the §5.1 test oracle: DOM paint is otherwise unobservable to pytest.
  function _renderSelfCheck(phase) {
    const V = [];
    try {
      // (1) foldRedirect set but no target — appends would leak / be dropped.
      if (S.foldRedirect && !S.foldTarget) {
        V.push('foldRedirect set with no foldTarget');
      }
      // (5) foldTarget detached from the live DOM.
      if (S.foldTarget && !document.body.contains(S.foldTarget)) {
        V.push('foldTarget detached from document');
      }
      // (3) compactionDiv non-null outside an active fold (post-turn phase).
      if (phase === 'post-turn' && S.compactionDiv) {
        V.push('compactionDiv non-null after turn end');
      }
      // (2) a .tool leaked as a direct child of #chat WHILE folding (it should
      //     have been routed into the fold area by _foldHost).
      if (S.foldRedirect) {
        const chat = document.getElementById('chat');
        if (chat) {
          for (const ch of chat.children) {
            if (ch.classList && ch.classList.contains('tool')) {
              V.push('.tool leaked into #chat during fold'); break;
            }
          }
        }
      }
      // (4) every rendered .tool[id] has a toolData record.
      document.querySelectorAll('.tool[id]').forEach(function (el) {
        if (!Object.prototype.hasOwnProperty.call(toolData, el.id)) {
          V.push('tool container without toolData: ' + el.id);
        }
      });
      // (6) §6-paired: a STILL-STREAMING bar must not have an active
      //     fold-expand button (folded turns don't exist until endCompaction).
      if (S.compactionDiv) {
        const b = (S.compactionDiv.closest('.compaction') || S.compactionDiv).querySelector('.act-show-folded'); /* 1039d */
        if (b && b.getAttribute('data-shown') === '1') {
          V.push('streaming bar has an active fold-expand button');
        }
      }
      // (7) RETIRED 953: since 949 ALL levels carry .l2-pick (distill
      //     selection); the old L2-forbidden rule spammed false violations.
    } catch (e) {
      V.push('selfcheck threw: ' + e);
    }
    if (V.length) {
      console.error('[render-selfcheck' + (phase ? ':' + phase : '')
        + '] ' + V.length + ' violation(s): ' + V.join(' | '));
    } else if (_renderTrace) {
      console.log('[render-selfcheck' + (phase ? ':' + phase : '') + '] clean');
    }
    return V;
  }

  // Some code paths (the live click guard) historically read
  // window.currentCompactionDiv. Expose a read-only mirror so that guard and
  // any external reader keep working without owning the state.
  function _syncMirror() {
    window.currentCompactionDiv = S.compactionDiv;
  }

  // ── lib availability (read from window; index.html sets these) ───────────
  function hasMarked() { return !!window._hasMarked; }
  function hasHljs() { return !!window._hasHljs; }

  // ── helpers ──────────────────────────────────────────────────────────────
  function escapeHtml(unsafe) {
    return String(unsafe)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function _msgTools() {  /* 1061: grouped */
    return '<span class="msg-tools"><span class="dots">\u22ef</span>' +
      '<span class="msg-menu">' +
        '<div class="item act-turnstate">Drop turn</div>' +
        '<div class="item act-pin">Pin turn</div>' +
        '<div class="item act-dropthink menu-sep"></div>' +
        '<div class="item act-copy menu-sep">Copy</div>' +
        '<div class="item act-copyturn">Copy turn</div>' +
        '<div class="item act-copymode">Mode: visible</div>' +
        '<div class="item danger act-redact menu-sep">Redact secret</div>' +  /* 1132 redact */
        '<div class="item danger act-delturn">Delete turn</div>' +  /* 1133 delete-turn */
        '<div class="item seqinfo act-seqjump" style="opacity:.7;font-size:11px"></div>' +  /* 1054 */
      '</span></span>';
  }
  function _stampId(el, id) {
    if (el && id) el.setAttribute('data-turn-id', id);
    if (el && id && window._seqMap807 && window._seqMap807[id] != null)
      el.setAttribute('data-seq', window._seqMap807[id]);
    return el;
  }

  // patch145: Level-2 selective roll-up. Checkbox per level-1 bar; a floating
  // control appears when >=2 are checked; click -> bridge rollup_selected.
  function _ensureL2Pick(bar) {
    if (!bar || bar.querySelector('.l2-pick')) return;
    const hdr = bar.querySelector('.compaction-header');
    if (!hdr) return;
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.className = 'l2-pick';
    box.title = 'select summary';
    box.style.cssText = 'appearance:none;-webkit-appearance:none;'
      + 'width:13px;height:13px;margin-right:6px;cursor:pointer;'
      + 'border:1px solid #30363d;border-radius:3px;background:#161b22;';
    box.addEventListener('change', function () {
      box.style.background = box.checked ? '#1f6feb' : '#161b22';
      box.style.borderColor = box.checked ? '#1f6feb' : '#30363d';
    });
    box.addEventListener('click', function (e) { e.stopPropagation(); });
    box.addEventListener('change', _updateL2Control);
    hdr.insertBefore(box, hdr.firstChild);
  }
  function _checkedL1Bars() {
    return Array.prototype.slice.call(
      document.querySelectorAll('.compaction[data-level="1"] .l2-pick:checked'))
      .map(function (b) { return b.closest('.compaction'); })
      .filter(Boolean);
  }
  function _checkedBars() {
    return Array.prototype.slice.call(
      document.querySelectorAll('.compaction .l2-pick:checked'))
      .map(function (b) { return b.closest('.compaction'); })
      .filter(Boolean);
  }
  function _doDistill() {
    const bars = _checkedBars();
    if (bars.length < 1) return;
    const pairs = bars.map(function (bar) {
      const f = bar.getAttribute('data-from');
      const t = bar.getAttribute('data-to');
      return [f === '' ? null : parseInt(f, 10),
              t === '' ? null : parseInt(t, 10)];
    }).filter(function (p) { return p[0] != null && p[1] != null; });
    if (!pairs.length) return;
    if (window._bridgeCall)
      window._bridgeCall('distill_selected', [JSON.stringify(pairs)]);
    document.querySelectorAll('.l2-pick:checked').forEach(function (b) {
      b.checked = false;
    });
    const ctrl = document.getElementById('l2-rollup-ctrl');
    if (ctrl) ctrl.remove();
  }
  function _updateL2Control() {
    const all = _checkedBars();
    const bars = _checkedL1Bars();
    let ctrl = document.getElementById('l2-rollup-ctrl');
    if (all.length < 1) { if (ctrl) ctrl.remove(); return; }
    if (!ctrl) {
      ctrl = document.createElement('div');
      ctrl.id = 'l2-rollup-ctrl';
      ctrl.style.cssText = 'position:fixed;bottom:16px;right:16px;z-index:9999;'
        + 'display:flex;gap:8px;font-size:12px;font-weight:bold;';
      document.body.appendChild(ctrl);
    }
    let _tk = 0;
    all.forEach(function (b) {
      const v = parseInt(b.getAttribute('data-tokens') || '', 10);
      if (!isNaN(v)) _tk += v;
    });
    const _tkTxt = _tk > 0
      ? ' (' + (_tk >= 1000 ? (_tk / 1000).toFixed(1) + 'k' : _tk) + ')'
      : '';
    ctrl.innerHTML = '';
    const mkBtn = function (txt, fn, bg) {
      const b = document.createElement('div');
      b.style.cssText = 'background:' + bg + ';color:#fff;padding:8px 14px;'
        + 'border-radius:6px;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.4);';
      b.textContent = txt;
      b.addEventListener('click', fn);
      ctrl.appendChild(b);
    };
    if (bars.length >= 2)
      mkBtn('roll up ' + bars.length + ' Lvl 1', _doL2Rollup, '#1f6feb');
    const _anyD = all.some(function (b) { const p = b.querySelector('.l2-pick'); return p && p.getAttribute('data-distilled') === '1'; });
    mkBtn((_anyD ? 'redistill ' : 'distill ') + all.length + ' to findings' + _tkTxt, _doDistill, '#a371f7');
  }
  function _doL2Rollup() {
    const bars = _checkedL1Bars();
    if (bars.length < 2) return;
    const pairs = bars.map(function (bar) {
      const f = bar.getAttribute('data-from');
      const t = bar.getAttribute('data-to');
      return [f === '' ? null : parseInt(f, 10),
              t === '' ? null : parseInt(t, 10)];
    }).filter(function (p) { return p[0] != null && p[1] != null; });
    if (pairs.length < 2) return;
    window._l2AnchorId = (bars[0] && bars[0].id) ? bars[0].id : null;
    window._l2SupersededIds = bars.map(function (b) { return b.id; }).filter(Boolean);
    const ctrl = document.getElementById('l2-rollup-ctrl');
    if (ctrl) ctrl.textContent = 'rolling up' + decodeURIComponent('%E2%80%A6');
    if (window._bridgeCall)
      window._bridgeCall('rollup_selected', [JSON.stringify(pairs)]);
    document.querySelectorAll('.l2-pick:checked').forEach(function (b) {
      b.checked = false;
    });
    if (ctrl) ctrl.remove();
  }

  // THE single "where does a new top-level container go right now" rule.
  // During a fold expand it is the bar's fold area; otherwise #chat. All three
  // append paths (appendHtml, startTool, startBatch) obey this — the unified
  // version of patch 98's down payment.
  function _barByRange(f, t) {
    return Array.prototype.slice.call(document.querySelectorAll('.compaction'))
      .find(function (b) {
        return b.getAttribute('data-from') == String(f)
            && b.getAttribute('data-to') == String(t);
      }) || null;
  }
  let _distillT = { bars: [], acc: 0, t0: 0 };  // 954b
  function distillStart(pairs) {
    _distillT = { bars: [], acc: 0, t0: Date.now() };
    (pairs || []).forEach(function (p) {
      const b = _barByRange(p[0], p[1]);
      if (!b) return;
      const hdr = b.querySelector('.compaction-header');
      const old = b.querySelector('.instr');
      if (old) old.remove();
      delete _instr[b.id];
      if (hdr) instrStart(b.id, hdr, { timer: true, tokens: true });
      _distillT.bars.push(b.id);  // 954b
      const lbl = b.querySelector('.clabel');
      if (lbl && !b.querySelector('.distill-badge')) {
        const s = document.createElement('span');
        s.className = 'distill-badge';
        s.style.cssText = 'margin-left:8px;color:#b08850;font-size:11px;';
        s.textContent = 'distilling\u2026';
        lbl.appendChild(s);
      }
    });
  }
  function distillDone(ranges, digestBody, digestTitle) {
    (ranges || []).forEach(function (p) {
      const b = _barByRange(p[0], p[1]);
      if (!b) return;
      const _cbody = b.querySelector('.compaction-body');
      if (_cbody) _cbody.style.opacity = '0.75';  // 951c: readable
      const badge = b.querySelector('.distill-badge');
      if (badge) { badge.textContent = 'distilled'; badge.style.color = '#b08850'; }
      else {
        const lbl = b.querySelector('.clabel');
        if (lbl) {
          const s = document.createElement('span');
          s.className = 'distill-badge';
          s.style.cssText = 'margin-left:8px;color:#b08850;font-size:11px;';
          s.textContent = 'distilled';
          lbl.appendChild(s);
        }
      }
      if (digestTitle) {  // 954b: title stamped live
        const hdr2 = b.querySelector('.compaction-header');
        if (hdr2 && !b.querySelector('.distill-title')) {
          const tt = document.createElement('div');
          tt.className = 'distill-title';
          tt.style.cssText = 'font-size:11px;color:#8b949e;font-weight:bold;'
            + 'flex-basis:100%;text-align:center;order:-1;';
          tt.textContent = digestTitle;
          hdr2.insertBefore(tt, hdr2.firstChild);  // 956: grid handles rows
        }
      }
      if (digestBody) {
        const summ = b.querySelector('.summary');
        if (summ) {
          b.setAttribute('data-summary-md', digestBody);
          if (window._hasMarked) {
            try { summ.innerHTML = marked.parse(digestBody); window._cwStripWsNodes(summ); summ.style.whiteSpace = 'normal'; /* 1038d */ }
            catch (e) { summ.textContent = digestBody; }
          } else { summ.textContent = digestBody; }
        }
      }
      try { instrStop(b.id, digestBody ? Math.round(digestBody.length / 4) : null); }
      catch (e) {}
      const pick = b.querySelector('.l2-pick');
      if (pick) { pick.setAttribute('data-distilled','1'); pick.style.opacity = '1'; pick.style.background = '#21262d'; pick.style.borderColor = '#30363d'; }  // 968: muted marker, still clickable
    });
  }
  function distillPP(pp) {
    const total = pp.total || 0, done = pp.processed || 0;
    if (!total) return;
    const pct = Math.min(100, Math.round(done * 100 / total));
    if (_distillT.gen) return;  // 957: delta owns it now
    const ms = pp.time_ms || 0;
    const tps = (done > 0 && ms > 0) ? Math.round(done / (ms / 1000)) : 0;
    _distillT.bars.forEach(function (bid) {
      const rec = _instr[bid];
      if (rec && rec.rateSpan) {
        rec.rateSpan.textContent = 'pp ' + pct + '%'
          + (tps ? ' \u00b7 ' + (tps >= 1000 ? (tps/1000).toFixed(1) + 'k' : tps) + ' tk/s' : '');
      }
    });
  }
  function distillDelta(piece) {  // 954b: generation phase
    _distillT.gen = true;  // 957: generation phase owns timeSpan
    _distillT.acc += (piece || '').length;
    const el = (Date.now() - _distillT.t0) / 1000;
    const toks = Math.round(_distillT.acc / 4);
    const tps = el > 0.3 ? Math.round(toks / el) : 0;
    _distillT.bars.forEach(function (bid) {
      const rec = _instr[bid];
      if (rec && rec.rateSpan && tps) {
        rec.rateSpan.textContent = tps + ' tk/s';
      }
      if (rec && rec.tokSpan) rec.tokSpan.textContent = toks + ' tokens';
    });
  }
  window.distillDelta = distillDelta;
  window.distillPP = distillPP;
  window.distillStart = distillStart;
  window.distillDone = distillDone;
  function _foldHost() {
    if (S.foldRedirect && S.foldTarget) return S.foldTarget;
    return document.getElementById('chat');
  }

  function appendHtml(html) {
    if (S.foldRedirect && !S.foldTarget) {
      console.error('[expand] foldRedirect set but no target -- '
        + 'dropping append to avoid leaking into main chat');
      return null;
    }
    const target = _foldHost();
    const div = document.createElement('div');
    div.innerHTML = html; if (window._cwStripWsNodes) window._cwStripWsNodes(div);
    target.appendChild(div);
    return div.firstElementChild;
  }

  // ── config (mirrored on window so chat.py's setInstrConfig still works) ───
  window.craftwerkConfig = window.craftwerkConfig || {
    timer_thinking: true, timer_tools: true, timer_compaction: true,
    tokens_thinking: true, tokens_compaction: true,
    exp_tools: true, exp_summaries: true, exp_thinking: true,
    auto_collapse: false,
  };
  function cfg() { return window.craftwerkConfig || {}; }

  // ── header instrumentation (timer + token counter) ───────────────────────
  function _estTokens(text) {
    return Math.max(0, Math.round((text || "").length / 4));
  }
  function instrStart(id, headerEl, opts) {
    if (!headerEl || _instr[id]) return;
    opts = opts || {};
    const wrap = document.createElement('span');
    wrap.className = 'instr';
    wrap.style.cssText = 'font-size:10px;color:#6e7681;font-weight:normal;'
      + 'display:inline-flex;justify-content:flex-end;'
      + 'font-variant-numeric:tabular-nums;white-space:nowrap;';
    let html = '';
    if (opts.timer) html += '<span class="instr-rate" style="margin-left:10px;font-variant-numeric:tabular-nums;"></span>'
                          + '<span class="instr-time" style="margin-right:12px;display:inline-block;min-width:60px;text-align:right;font-variant-numeric:tabular-nums;">0s</span>';  // 968: time before tok
    if (opts.tokens) html += '<span class="instr-tok" style="display:inline-block;min-width:72px;text-align:right;font-variant-numeric:tabular-nums;">0 tokens</span>';  // 968: tok LAST (rightmost, aligns idle+live)
    wrap.innerHTML = html;
    headerEl.appendChild(wrap);
    const rec = {
      t0: Date.now(), iv: null,
      timeSpan: wrap.querySelector('.instr-time'),
      spin: wrap.querySelector('.instr-spin'),
      tokSpan: wrap.querySelector('.instr-tok'),
      rateSpan: wrap.querySelector('.instr-rate'),
    };
    if (opts.timer && rec.timeSpan) {
      const frames = ['\u280b','\u2819','\u2839','\u2838','\u283c','\u2834','\u2826','\u2827','\u2807','\u280f'];
      let f = 0;
      rec.iv = setInterval(() => {
        const s = ((Date.now() - rec.t0) / 1000).toFixed(1);
        rec.timeSpan.textContent = s + 's';
        if (rec.spin) rec.spin.textContent = frames[(f++) % 4];  // 957: no-op (spin null)
      }, 250);
    }
    if (opts.timer) wrap.classList.add('instr-live');  // 960
    _instr[id] = rec;
  }
  function instrTokens(id, text) {
    const rec = _instr[id];
    if (rec && rec.tokSpan) rec.tokSpan.textContent = _estTokens(text) + ' tokens';
  }
  function instrStop(id, finalTokens) {
    const rec = _instr[id];
    if (!rec) return;
    if (rec.iv) clearInterval(rec.iv);
    if (rec.spin) rec.spin.remove();
    if (rec.timeSpan) rec.timeSpan.style.display = 'none';  // 951b: no idle 0.0s
    if (rec.rateSpan) rec.rateSpan.textContent = '';  // 963: tk/s vanishes on stop
    if (rec.tokSpan && finalTokens !== null && finalTokens !== undefined) {
      rec.tokSpan.textContent = finalTokens + ' tokens';
    }
    { const w = rec.tokSpan && rec.tokSpan.closest('.instr'); if (w) w.classList.remove('instr-live'); }  // 960
    delete _instr[id];
  }

  // patch235: detach folded (in_context=0) turns from #chat after a fold.
  // BLACKLIST — removes ONLY store-named ids; an id absent from the DOM is a
  // no-op, so this structurally cannot over-remove (the 233 whitelist bug).
  // Never touches .compaction bars or anything inside .folded-area.
  // patch236 PROBE (revert after 235 verified): periodic DOM census.
  (function () {
    function _census() {
      try {
        var chat = document.getElementById('chat');
        var nodes = chat ? chat.querySelectorAll('*').length : -1;
        var tools = document.querySelectorAll('.tool[id]').length;
        var timers = Object.keys((window._instr || {})).length;
      } catch (e) {}
    }
    setInterval(_census, 20000);
    setTimeout(_census, 1500);
  })();

  window.pruneFoldedTurns = function (removeIds) {
    if (!removeIds || !removeIds.length) return;
    var removed = 0;
    removeIds.forEach(function (rid) {
      if (!rid) return;
      // tool containers live by #id (== tool_call_id); turns by data-turn-id.
      var el = document.getElementById(rid);
      if (!el) {
        var nodes = document.querySelectorAll('[data-turn-id="' + rid + '"]');
        if (nodes.length) el = nodes[0];
      }
      if (!el) return;                                  // absent → no-op
      if (el.closest('.compaction') || el.closest('.folded-area')) return;
      try {
        el.querySelectorAll('.tool[id]').forEach(function (t) {
          try { instrStop(t.id); } catch (e) {}
        });
        if (el.classList && el.classList.contains('tool')) {
          try { instrStop(el.id); } catch (e) {}
        }
      } catch (e) {}
      el.remove();
      removed++;
    });
    try {
      console.log('[prune] removed ' + removed +
        ' folded node(s)');
    } catch (e) {}
  };

  // ── markdown / summary rendering ──────────────────────────────────────────
  function setOutputPreview(v) { S.outPrev = !!v; }

  function rerenderMarkdown(on) {
    S.outPrev = !!on;
    try { rerenderSummaries(on); } catch (e) {}
    document.querySelectorAll('.msg-assistant[data-md]').forEach(el => {
      const src = el.getAttribute('data-md') || '';
      const sid = el.getAttribute('data-turn-id');
      let md = src;
      if (((md.match(/```/g) || []).length) % 2 !== 0) md += '\n```';
      if (on && hasMarked()) {
        try { el.innerHTML = marked.parse(md); }
        catch (e) { el.innerHTML = '<pre><code>' + escapeHtml(src) + '</code></pre>'; }
      } else {
        el.innerHTML = '<pre><code>' + escapeHtml(src) + '</code></pre>';
      }
      el.querySelectorAll('pre').forEach(pre => {
        if (!pre.querySelector('.code-header')) {
          pre.innerHTML = '<div class="code-header">'
            + '<button class="collapse-btn">\u25bc Collapse</button>'
            + '<button class="copy-btn">\ud83d\udccb Copy</button></div>' + pre.innerHTML;
        }
        const code = pre.querySelector('code');
        if (code && !code.classList.contains('hljs') && hasHljs()) {
          try { hljs.highlightElement(code); } catch (e) {}
        }
      });
      if (!el.querySelector('.msg-tools')) el.insertAdjacentHTML('afterbegin', _msgTools());
      if (sid) el.setAttribute('data-turn-id', sid);
      el.setAttribute('data-md', src);
    });
  }

  function renderSummaryNode(bar) {
    if (!bar) return;
    const summ = bar.querySelector('.summary');
    if (!summ) return;
    const src = bar.getAttribute('data-summary-md');
    if (src == null) return;
    const body = src.trim();
    if (S.outPrev && hasMarked()) {
      try { summ.innerHTML = marked.parse(body); }
      catch (e) { summ.textContent = body; }
    } else {
      summ.textContent = body;
    }
  }
  function rerenderSummaries(on) {
    S.outPrev = !!on;
    document.querySelectorAll('.compaction').forEach(function (bar) {
      if (bar.getAttribute('data-summary-md') != null) renderSummaryNode(bar);
    });
  }

  // ── user / assistant / thinking ───────────────────────────────────────────
  function appendUser(text, id, images) {
    let imgs = '';  /* r-131: the turn's images as PNG thumbnails, data URIs the host built */
    (images || []).forEach(function (u) {
      if (typeof u === 'string' && u.indexOf('data:image/png;base64,') === 0)
        imgs += '<img class="msg-image" src="' + u + '" style="max-width:200px;max-height:140px;' +
                'border-radius:4px;margin:6px 6px 0 0;display:inline-block">';
    });
    const el = appendHtml('<div class="msg msg-user">' + _msgTools() +
      escapeHtml(text) + (imgs ? '<div class="msg-images">' + imgs + '</div>' : '') + '</div>');  /* 1052 */
    _stampId(el, id);
    if (!S.foldRedirect && window.forceScrollBottom) window.forceScrollBottom();  // patch820: folded turns must not drive autofollow
  }

  function _newThinkDiv() {  /* 1061 */
    const c = cfg();
    const open = (c.exp_thinking !== false);
    const cls = 'think empty' + (open ? '' : ' collapsed');
    return appendHtml(
      '<div class="' + cls + '">' +
        '<div class="think-header">' +
          '<span class="think-label">\ud83d\udcad thinking</span>' +
          '<span class="think-tok"></span>' +
        '</div>' +
        '<div class="think-body"></div>' +
      '</div>'
    );
  }
  window._droppedThinking1060 = window._droppedThinking1060 || new Set();
  window._keptThinking1065 = window._keptThinking1065 || new Set();
  function _pushDroppedThinking() {  /* 1060, 1073b: suppressed during bulk */
    if (window._bulkThinking1073) return;
    try { window._bridge && window._bridge.set_thinking_dropped(JSON.stringify(Array.from(window._droppedThinking1060))); } catch (e) {}
    try { window._bridge && window._bridge.set_thinking_kept(JSON.stringify(Array.from(window._keptThinking1065))); } catch (e) {}  /* 1065 */
  }
  function syncThinkHeader(div) {  /* 1062b: SOLE label writer - glyph, brackets, no arrow */
    const lbl = div.querySelector('.think-label');
    const _drp = div.classList.contains('think-dropped');
    if (lbl) lbl.innerText = '\ud83d\udcad ' + (_drp ? '[ thinking ]' : 'thinking');
    try {  /* 1069b: suffix-only - instrTokens owns the number */
      const tk = div.querySelector('.think-tok');
      if (tk && tk.textContent) {
        const base = tk.textContent.replace(/ dropped$/, '');
        tk.textContent = _drp ? (base + ' dropped') : base;
      }
    } catch (e) {}
  }
  function _setThinkDropped(div, dropped) {  /* 1061 */
    const tid = div.getAttribute('data-think-for');
    if (!tid) return;
    div.classList.toggle('think-dropped', dropped);
    syncThinkHeader(div);
    if (dropped) { window._droppedThinking1060.add(tid); window._keptThinking1065.delete(tid); }
    else { window._droppedThinking1060.delete(tid); if (cfg().strip_thinking) window._keptThinking1065.add(tid); }  /* 1065: restore under global strip = explicit keep */
    _pushDroppedThinking();
  }
  window.syncAllThinkStates = function () {  /* 1066: setting/per-block derived state, pre-send */
    try {
      var strip = !!cfg().strip_thinking;
      document.querySelectorAll('.think[data-think-for]').forEach(function (div) {
        var tid = div.getAttribute('data-think-for');
        var dropped = window._droppedThinking1060.has(tid) || (strip && !window._keptThinking1065.has(tid));
        div.classList.toggle('think-dropped', dropped);
        syncThinkHeader(div);
      });
    } catch (e) {}
  };
  window.setAllThinking = function (dropped) {  /* 1070, 1073b: bulk with ONE bridge push */
    try {
      window._bulkThinking1073 = true;
      document.querySelectorAll('.think[data-think-for]').forEach(function (div) {
        _setThinkDropped(div, !!dropped);
      });
    } finally {
      window._bulkThinking1073 = false;
      _pushDroppedThinking();
    }
  };
  window.setStripThinking = function (on) {  /* 1066: live toggle from settings */
    try {
      window.craftwerkConfig = window.craftwerkConfig || {};
      window.craftwerkConfig.strip_thinking = !!on;
      window.syncAllThinkStates();
    } catch (e) {}
  };
  window.applyThinkingStates = function (states) {  /* 1064: assembler truth */
    try {
      Object.keys(states || {}).forEach(function (id) {
        document.querySelectorAll('.think[data-think-for="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]').forEach(function (div) {
          div.classList.toggle('think-dropped', !states[id]);
          syncThinkHeader(div);
        });
      });
    } catch (e) {}
  };
  window.applyPinnedState = function (turnId, on) {  /* 1062b */
    document.querySelectorAll('[data-turn-id="' + (window.CSS && CSS.escape ? CSS.escape(turnId) : turnId) + '"]')
      .forEach(function (el) { el.classList.toggle('turn-pinned', !!on); });
  };

  function startAssistant() {
    S.thinkDiv = _newThinkDiv();
    S.thinkBody = S.thinkDiv.querySelector('.think-body');
    S.thinkDiv.id = S.thinkDiv.id ||
      ('think-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7));
    const c = cfg();
    const hdr = S.thinkDiv.querySelector('.think-header');
    if (hdr && (c.timer_thinking || c.tokens_thinking)) {
      instrStart(S.thinkDiv.id, hdr,
        { timer: !!c.timer_thinking, tokens: !!c.tokens_thinking });
    }
    S.assistantDiv = appendHtml('<div class="msg msg-assistant">' + _msgTools() + '</div>');
    if (S.pendingAssistantId) {
      _stampId(S.assistantDiv, S.pendingAssistantId);
      if (S.thinkDiv) S.thinkDiv.setAttribute('data-think-for', S.pendingAssistantId);  /* 1060 */
      S.pendingAssistantId = null;
    }
    S.content = "";
  }

  function appendChunk(text) {
    if (!S.assistantDiv) startAssistant();
    S.content += text;
    renderContent();
  }

  function renderContent() {
    if (!S.assistantDiv) return;
    const savedId = S.assistantDiv.getAttribute('data-turn-id');
    S.assistantDiv.setAttribute('data-md', S.content);

    let md = S.content;
    if (((md.match(/```/g) || []).length) % 2 !== 0) md += '\n```';

    if (S.outPrev && hasMarked()) {
      try { S.assistantDiv.innerHTML = marked.parse(md); }
      catch (e) {
        S.assistantDiv.innerHTML = '<pre><code>' + escapeHtml(S.content) + '</code></pre>';
      }
    } else {
      S.assistantDiv.innerHTML = '<pre><code>' + escapeHtml(S.content) + '</code></pre>';
    }

    S.assistantDiv.querySelectorAll('pre').forEach(pre => {
      if (!pre.querySelector('.code-header')) {
        pre.innerHTML =
          '<div class="code-header">' +
          '<button class="collapse-btn">\u25bc Collapse</button>' +
          '<button class="copy-btn">\ud83d\udccb Copy</button>' +
          '</div>' + pre.innerHTML;
      }
      const code = pre.querySelector('code');
      if (code && !code.classList.contains('hljs') && hasHljs()) {
        try { hljs.highlightElement(code); } catch (e) {}
      }
    });
    if (!S.assistantDiv.querySelector('.msg-tools')) {
      S.assistantDiv.insertAdjacentHTML('afterbegin', _msgTools());
    }
    if (savedId) S.assistantDiv.setAttribute('data-turn-id', savedId);
  }

  function appendThinkChunk(text) {
    if (!S.thinkDiv) {
      S.thinkDiv = _newThinkDiv();
      S.thinkBody = S.thinkDiv.querySelector('.think-body');
    }
    if (S.thinkDiv.classList.contains('empty')) S.thinkDiv.classList.remove('empty');
    S.thinkBody.innerText += text;
    if (S.thinkDiv && S.thinkDiv.id) instrTokens(S.thinkDiv.id, S.thinkBody.innerText);
  }

  function stampLastAssistant(id) {
    if (!id) return;
    const bubbles = document.querySelectorAll('.msg-assistant:not([data-turn-id])');
    if (bubbles.length) bubbles[bubbles.length - 1].setAttribute('data-turn-id', id);
    if (bubbles.length && window._seqMap807 && window._seqMap807[id] != null)
      bubbles[bubbles.length - 1].setAttribute('data-seq', window._seqMap807[id]);  /* 1068a */
    const th = document.querySelectorAll('.think:not([data-think-for])');  /* 1060 */
    if (th.length) {
      th[th.length - 1].setAttribute('data-think-for', id);
      window.syncAllThinkStates && window.syncAllThinkStates();  /* 1066: state correct from birth */
    }
  }

  function finishThinking() {
    if (S.thinkDiv) {
      if (!S.thinkBody || !S.thinkBody.innerText.trim()) {
        S.thinkDiv.classList.add('empty');
      } else {
        const c = cfg();
        const keepOpen = c.auto_collapse ? false : (c.exp_thinking !== false);
        S.thinkDiv.classList.toggle('collapsed', !keepOpen);
        syncThinkHeader(S.thinkDiv);  /* 1062b */
      }
    }
    if (S.thinkDiv && S.thinkDiv.id) {
      instrStop(S.thinkDiv.id,
        (S.lastThinkTokens !== undefined ? S.lastThinkTokens : null));
      S.lastThinkTokens = undefined;
    }
    S.thinkDiv = null;
    S.thinkBody = null;
    try { _renderSelfCheck('post-turn'); } catch (e) {}
  }

  // ── tools / batches ────────────────────────────────────────────────────────
  function summarizeArgs(args) {
    if (!args || typeof args !== 'object') return '...';
    const keys = Object.keys(args);
    if (keys.length === 0) return '';
    const priority = ['path', 'query', 'command', 'name', 'pattern', 'directory'];
    for (const k of priority) {
      if (k in args) {
        const v = String(args[k]);
        return k + '=' + (v.length > 60 ? v.slice(0, 57) + '...' : v);
      }
    }
    return '...';
  }

  function startBatch(count, names) {
    const html = '<div class="batch-container collapsed" style="border-left: 3px solid #d29922; margin: 10px 0; background: rgba(210, 153, 34, 0.05); border-radius: 4px;">' +
      '<div class="batch-header" style="cursor: pointer; color: #d29922; font-size: 11px; font-weight: bold; padding: 5px 10px 5px 7px; user-select: none;">PARALLEL BATCH (' + count + ' tools)</div>' +
      '<div class="batch-tools" style="padding-left: 10px; display: none;"></div></div>';
    const div = document.createElement('div');
    div.innerHTML = html; if (window._cwStripWsNodes) window._cwStripWsNodes(div);
    const host = _foldHost();
    host.appendChild(div.firstElementChild);

    const newBatch = host.lastElementChild;
    S.batchDiv = newBatch.querySelector('.batch-tools');

    const tools = Array.from(host.querySelectorAll(':scope > .tool')).slice(-count);
    tools.forEach(t => S.batchDiv.appendChild(t));
  }

  function endBatch(count) { S.batchDiv = null; }

  // patch193: skill container. A skill span groups every tool row emitted
  // between startSkill and endSkill. While S.skillDiv is set, _foldHost
  // (via the body element) is where new tool containers land — see the
  // skill-body push below. endSkill clears the active span.
  function startSkill(name, writeAuth) {
    const collapsed = cfg().exp_tools ? '' : ' collapsed';
    const ro = (writeAuth && writeAuth !== 'read');
    const badge = ro
      ? '<span class="skill-auth skill-auth-write">write_authority=' + escapeHtml(writeAuth) + '</span>'
      : '<span class="skill-auth skill-auth-read">read-only</span>';
    const html = '<div class="skill' + collapsed + (ro ? ' skill-auth-write-box' : '') + '">' +
      '<div class="skill-header">' +
      '<span class="skill-name">\ud83e\udde9 skill: ' + escapeHtml(name) + '</span>' +
      badge +
      '<span class="skill-status">active\u2026</span>' +
      '</div>' +
      '<div class="skill-body"></div></div>';
    const div = document.createElement('div');
    div.innerHTML = html; if (window._cwStripWsNodes) window._cwStripWsNodes(div);
    const node = div.firstElementChild;
    _foldHost().appendChild(node);
    S.skillDiv = node;
    S.skillBody = node.querySelector('.skill-body');
    const hdr = node.querySelector('.skill-header');
    if (hdr) hdr.addEventListener('click', () => node.classList.toggle('collapsed'));
  }

  function endSkill() {
    if (S.skillDiv) {
      const st = S.skillDiv.querySelector('.skill-status');
      if (st) st.textContent = 'done';
      S.skillDiv.classList.add('skill-done');
    }
    S.skillDiv = null;
    S.skillBody = null;
  }

  function startTool(id, name, args) {
    if (document.getElementById(id)) return;
    toolData[id] = { name: name, args: args };
    const argSummary = summarizeArgs(args);
    const tc = cfg().exp_tools ? '' : ' collapsed';
    const html = '<div class="tool' + tc + '" id="' + id + '">' +
      '<div class="tool-header">' +
      '<span class="tool-name">\u2699\ufe0f ' + escapeHtml(name) + '(' + escapeHtml(argSummary) + ')</span>' +
      '<span class="tool-status">running\u2026</span>' +
      '</div>' +
      '<div class="tool-body">' +
      '<div class="label">arguments</div>' +
      '<pre><code>' + escapeHtml(JSON.stringify(args || {}, null, 2)) + '</code></pre>' +
      '<div class="label">output</div>' +
      '<pre><code class="tool-output">\u2026</code></pre>' +
      '</div></div>';
    const div = document.createElement('div');
    div.innerHTML = html; if (window._cwStripWsNodes) window._cwStripWsNodes(div);
    if (S.batchDiv) {
      S.batchDiv.appendChild(div.firstElementChild);
    } else if (S.skillBody) {
      S.skillBody.appendChild(div.firstElementChild);
    } else {
      _foldHost().appendChild(div.firstElementChild);
    }
    const c = cfg();
    if (c.timer_tools) {
      const el = document.getElementById(id);
      const hdr = el && el.querySelector('.tool-header');
      if (hdr) instrStart(id, hdr, { timer: true, tokens: false });
    }
  }

  function updateToolArgs(id, raw_args) {
    const el = document.getElementById(id);
    if (!el) return;
    const pre = el.querySelector('.tool-body pre code');
    if (pre) pre.textContent = raw_args;
    try {
      const args = JSON.parse(raw_args);
      const summary = summarizeArgs(args);
      const originalName = toolData[id] ? toolData[id].name : 'tool';
      const nameEl = el.querySelector('.tool-name');
      if (nameEl) nameEl.textContent = '\u2699\ufe0f ' + originalName + '(' + summary + ')';
    } catch (e) { /* partial JSON */ }
  }

  function _ensureEvictedStyle() {
    if (document.getElementById('evicted-style')) return;
    var s = document.createElement('style');
    s.id = 'evicted-style';
    s.textContent = '.tool.tool-evicted{opacity:0.5;filter:grayscale(1);}'
      + '.tool.tool-evicted .tool-output{font-style:italic;color:#6e7681;}'
      + '.evicted-badge{font-size:10px;color:#6e7681;margin-left:8px;}';
    document.head.appendChild(s);
  }
  function endTool(id, is_err, out) {
    _ensureEvictedStyle();
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.add(is_err ? 'tool-err-border' : 'tool-ok-border');
    const status = el.querySelector('.tool-status');
    if (status) {
      status.textContent = is_err ? 'failed' : 'done';
      status.classList.add(is_err ? 'err' : 'ok');
    }
    const outNode = el.querySelector('.tool-output');
    if (outNode) {
      outNode.textContent = (out === null || out === undefined || out === '')
        ? '(no output)' : String(out);
      if (hasHljs()) { try { hljs.highlightElement(outNode); } catch (e) {} }
    }
    // patch174: grey the container when bytes were superseded/evicted.
    var _o = (out === null || out === undefined) ? '' : String(out);
    if (_o.indexOf('[superseded') === 0 || _o.indexOf('[evicted') === 0) {
      el.classList.add('tool-evicted');
      if (_o.indexOf('[evicted') === 0) evictedBadge(el, _o);
    } else {
      el.classList.remove('tool-evicted');
      clearEvictedBadge(el);
    }
    if (toolData[id]) { toolData[id].output = out; toolData[id].is_error = is_err; }
    instrStop(id, null);
    if (cfg().auto_collapse) {
      el.classList.add('collapsed');
      const h = el.querySelector('.tool-header');
      if (h && h.scrollIntoView && Date.now() >= (window._scrollLock813 || 0)) h.scrollIntoView({ block: 'nearest' });  // patch814
    }
  }

  function appendSystem(html) { appendHtml(html); }

  function setCompactionStatus(info) { window._compactionStatus = info || {}; }

  function jumpToLastCompaction() {
    const bars = document.querySelectorAll('.compaction');
    if (!bars.length) return false;
    bars[bars.length - 1].scrollIntoView({ behavior: 'smooth', block: 'start' });
    return true;
  }

  // ── compaction bar ──────────────────────────────────────────────────────────
  function startCompaction(foldedCount, level) {
    const c = cfg();
    const lv = parseInt(level || 1, 10) || 1;
    const cls = 'compaction collapsed' + (lv >= 2 ? ' compaction-l2' : '');
    const id = 'cmp-' + Date.now() + '-' + Math.random().toString(36).slice(2, 7);
    const lblTxt = (lv >= 2)
      ? ('\u27d0\u27d0 Lvl 2 \u00b7 compacting ' + foldedCount + ' summaries\u2026')
      : ('\u27d0 Lvl 1 \u00b7 compacting ' + foldedCount + ' turns\u2026');
    const html = '<div class="' + cls + '" data-level="' + lv + '" id="' + id + '">' +
      '<div class="compaction-header"><span class="clabel">' + lblTxt + '</span></div>' +
      '<div class="compaction-body">' +
        '<div class="summary"><i>summarizing\u2026</i></div>' +
        '<div class="folded"></div>' +
      '</div></div>';
    let _inPlace = false;
    const _anchor = (lv >= 2 && window._l2AnchorId)
      ? document.getElementById(window._l2AnchorId) : null;
    if (_anchor && _anchor.parentNode) {
      const wrap = document.createElement('div');
      wrap.innerHTML = html;
      const node = wrap.firstElementChild;
      _anchor.parentNode.insertBefore(node, _anchor);
      S.compactionDiv = node;
      _inPlace = true;
      try { node.scrollIntoView({ block: 'center' }); } catch (e) {}
    } else {
      S.compactionDiv = appendHtml(html);
    }
    if (lv >= 2 && S.compactionDiv) {
      S.compactionDiv.style.borderLeft = '3px solid #a371f7';
      S.compactionDiv.style.background = 'rgba(163, 113, 247, 0.06)';
    }
    _syncMirror();
    try {
      const hdr = S.compactionDiv.querySelector('.compaction-header');
      if (hdr && c.timer_compaction !== false) {
        instrStart(id, hdr, { timer: true, tokens: c.tokens_compaction !== false });
      }
    } catch (e) {}
    if (!_inPlace && window.forceScrollBottom) window.forceScrollBottom();
  }

  function compactionPP(pp) {
    if (!S.compactionDiv) return;
    if (S.compactionDiv.getAttribute('data-summary-md')) return; // deltas own it now
    const summ = S.compactionDiv.querySelector('.summary');
    if (!summ) return;
    const total = pp.total || 0, done = pp.processed || 0;
    if (!total) return;
    const pct = Math.min(100, Math.round(done * 100 / total));
    let eta = '';
    const ms = pp.time_ms || 0;
    if (done > 0 && ms > 0 && done < total) {
      eta = ' \u00b7 ETA ' + Math.max(1, Math.round((total - done) * (ms / done) / 1000)) + 's';
    }
    summ.innerHTML = '<i>prompt processing ' + pct + '%' + eta + '\u2026</i>';
    const rec = _instr[S.compactionDiv.id];  // 954: unified metrics slot
    if (rec && rec.rateSpan) {
      const tps = (done > 0 && ms > 0) ? Math.round(done / (ms / 1000)) : 0;
      rec.rateSpan.textContent = 'pp ' + pct + '%' + (tps ? ' \u00b7 ' + (tps >= 1000 ? (tps/1000).toFixed(1) + 'k' : tps) + ' tk/s' : '');
    }
  }
  function compactionProgress(chars, delta) {
    if (!S.compactionDiv || !S.compactionDiv.id) return;
    const summ = S.compactionDiv.querySelector('.summary');
    let acc = S.compactionDiv.getAttribute('data-summary-md') || '';
    if (delta) {
      acc += delta;
      S.compactionDiv.setAttribute('data-summary-md', acc);
      if (summ) summ.textContent = acc;
    } else if (summ && summ.querySelector('i')) {
      summ.textContent = '\u2026';
    }
    const rec = _instr[S.compactionDiv.id];
    if (rec && rec.rateSpan && delta) {  // 962: generation tk/s own span
      const el = (Date.now() - rec.t0) / 1000;
      if (el > 0.3) {
        const tps = Math.round((acc.length / 4) / el);
        rec.rateSpan.textContent = tps + ' tk/s';
      }
    }
    if (rec && rec.tokSpan) {
      const n = acc ? Math.round(acc.length / 4)
                    : Math.max(0, Math.round(chars / 4));
      rec.tokSpan.textContent = n + ' tokens';
    }
  }

  // Build the fold area + sticky controls with the CORRECT single scroll
  // parent from creation. .folded-area scrolls inside .compaction-body;
  // .fold-controls is a DIRECT child of .compaction-body (the one scroll
  // container) so position:sticky;bottom:0 binds to it. Structural fix for
  // the 89-92 nested-scroll churn — built right once, not re-patched in CSS.
  function _ensureFoldScaffold(div, foldedCount) {
    const cbody = div.querySelector('.compaction-body');
    if (!cbody) return;
    let folded = div.querySelector('.folded');
    if (!folded) {
      folded = document.createElement('div');
      folded.className = 'folded';
      cbody.appendChild(folded);
    }
    if (!folded.querySelector('.folded-area')) {
      folded.innerHTML = '<div class="folded-area"></div>';
    }
    { /* 1039e: refresh a surviving root-level bar's stale label */
      const _ex = cbody.parentElement.querySelector('.fold-controls');
      if (_ex) {
        const _n = foldedCount || 0;
        const _b = _ex.querySelector('.act-show-folded');
        if (_b && _n > 0 && _b.getAttribute('data-shown') !== '1') {
          _b.textContent = 'show ' + _n + ' original turns';
        }
      }
    }
    if (!cbody.parentElement.querySelector('.fold-controls')) { /* 1039b: root-level */
      const n = foldedCount || 0;
      const ctrls = document.createElement('div');
      ctrls.className = 'fold-controls';
      ctrls.innerHTML =
        '<button class="cbtn act-show-folded">show ' + n + ' original turns</button>' +
        '<button class="cbtn act-export-disk">export \u2192 disk</button>' +
        '<button class="cbtn act-export-editor">export \u2192 editor</button>' +
        '<button class="cbtn act-undo-fold" title="Put these turns back into the model\u2019s context; the summary leaves it. The next send pays their tokens. Showing them above is free.">undo compaction</button>';
      cbody.parentElement.appendChild(ctrls); /* 1039b: outside the inner scroller */
    }
  }

  // r-058: undo one fold - the controller flips the overlay in the store and replays the chat
  function undoCompaction(bar) {
    if (!bar || (S.compactionDiv && bar === S.compactionDiv)) return;  // still streaming its summary
    const f = bar.getAttribute('data-from'), t = bar.getAttribute('data-to');
    if (f == null || t == null || f === '' || t === '') return;
    if (window._bridgeCall) window._bridgeCall('undo_compaction', [parseInt(f, 10), parseInt(t, 10), bar.id]);
  }

  // r-057: the compaction navigation cluster - a jump line on a live fold, auto-jump, a lazy hover preview.
  // Replay never calls compactionJumpLine, and the preview asks the store only when a user hovers (54a guard).
  function jumpToCompaction(id) {
    const bar = document.getElementById(id);
    if (!bar) return false;
    window._followBottom = false;
    try { bar.scrollIntoView({ block: 'center' }); } catch (e) {}
    const was = bar.style.outline;
    bar.style.outline = '2px solid #58a6ff';
    setTimeout(function () { bar.style.outline = was; }, 1200);
    return true;
  }
  function compactionJumpLine(foldedCount) {
    const bar = S.compactionDiv;
    if (!bar || !bar.id) return null;
    const line = appendHtml('<div class="compaction-jump" data-target="' + bar.id + '" '
      + 'style="font-size:11px;color:#8b949e;margin:4px 0;">'
      + '\u27d0 Compacting ' + (foldedCount || 0) + ' turns '
      + '<a href="#" class="act-jump" style="color:#58a6ff;">\u2192 jump</a></div>');
    if (cfg().auto_jump_compaction) jumpToCompaction(bar.id);
    return line;
  }
  document.addEventListener('click', function (e) {
    const a = e.target.closest && e.target.closest('.act-jump');
    if (!a) return;
    e.preventDefault();
    const line = a.closest('.compaction-jump');
    if (line) jumpToCompaction(line.getAttribute('data-target'));
  });
  let _previewTimer = null;
  document.addEventListener('mouseover', function (e) {
    const hdr = e.target.closest && e.target.closest('.compaction-header');
    if (!hdr) return;
    const bar = hdr.closest('.compaction');
    if (!bar || bar.getAttribute('data-preview')) return;
    const f = bar.getAttribute('data-from'), t = bar.getAttribute('data-to');
    if (!f || !t) return;
    clearTimeout(_previewTimer);
    _previewTimer = setTimeout(function () {
      if (bar.getAttribute('data-preview')) return;
      bar.setAttribute('data-preview', 'pending');
      if (window._bridgeCall) window._bridgeCall('preview_folded_range', [parseInt(f, 10), parseInt(t, 10), bar.id]);
    }, 350);
  });
  function setFoldPreview(id, text) {
    const bar = document.getElementById(id);
    if (!bar) return;
    bar.setAttribute('data-preview', 'done');
    const hdr = bar.querySelector('.compaction-header');
    if (hdr) hdr.title = String(text || '');
  }

  function endCompaction(info) {
    info = info || {};
    const div = S.compactionDiv;
    S.compactionDiv = null;
    _syncMirror();
    if (!div) return;
    const id = div.id;
    document.querySelectorAll('.compaction-jump[data-target="' + id + '"]').forEach(function (l) {
      if (l.firstChild && l.firstChild.nodeType === 3)
        l.firstChild.textContent = '\u27d0 Compacted ' + (info.folded_count || 0) + ' turns ';
    });
    const fromS = info.covers_from_seq, toS = info.covers_to_seq;
    const n = info.folded_count || 0;
    const rangeTxt = (fromS != null && toS != null) ? (' (seq ' + fromS + '\u2013' + toS + ')') : '';
    const _l2 = ((info.level == null) ? 1 : info.level) >= 2;  // patch147
    const lbl = div.querySelector('.clabel');
    if (lbl) {
      const _fmtK = (x) => x >= 1000 ? (x/1000).toFixed(1) + 'k' : String(x);
      const _tf = info.tokens_folded || 0;
      const _st = info.summary_tokens;
      const tokTxt = (_tf > 0 && _st != null)
        ? (' \u00b7 ' + _fmtK(_tf) + ' \u2192 ' + _fmtK(_st) + ' tok') : '';
      lbl.textContent = _l2
        ? ('\u27d0\u27d0 Lvl 2 \u00b7 compacted \u00b7' + rangeTxt.replace(' (seq ', ' seq ').replace(')', '') + tokTxt)
        : ('\u27d0 Lvl 1 \u00b7 compacted \u00b7' + rangeTxt.replace(' (seq ', ' seq ').replace(')', '') + tokTxt);
      if (_l2) lbl.style.color = '#a371f7';  // 951
    }
    if (_l2) {
      div.classList.add('compaction-l2');
      div.style.borderLeft = '3px solid #a371f7';
      div.style.background = 'rgba(163, 113, 247, 0.06)';
    }
    if (_l2 && n > 0 && Array.isArray(window._l2SupersededIds)) {
      window._l2SupersededIds.forEach(function (bid) {
        const b = document.getElementById(bid);
        if (b && b !== div) b.remove();
      });
    }
    if (_l2) { window._l2AnchorId = null; window._l2SupersededIds = null; }
    let body = (info.summary || '').trim();
    // 958: split TITLE: first line -> centered title row (all bars, unified)
    if (!info.distilled && /^title:/i.test(body)) {
      const nl = body.indexOf('\n');
      const _ttl = (nl < 0 ? body.slice(6) : body.slice(6, nl)).trim();
      body = (nl < 0 ? '' : body.slice(nl + 1)).trim();
      const hdr = div.querySelector('.compaction-header');
      if (hdr && _ttl && !div.querySelector('.fold-title')) {
        const ft = document.createElement('div');
        ft.className = 'distill-title fold-title';
        ft.style.cssText = 'font-size:11px;color:#8b949e;font-weight:bold;'
          + 'grid-column:1 / -1;text-align:center;';
        ft.textContent = _ttl;
        hdr.insertBefore(ft, hdr.firstChild);
      }
    }
    const summ = div.querySelector('.summary');
    if (summ) {
      div.setAttribute('data-summary-md', body);
      if (S.outPrev && hasMarked()) {
        try { summ.innerHTML = marked.parse(body); }
        catch (e) { summ.textContent = body; }
      } else { summ.textContent = body; }
    }
    div.setAttribute('data-from', fromS == null ? '' : fromS);
    div.setAttribute('data-to', toS == null ? '' : toS);
    div.setAttribute('data-tokens',
      info.summary_tokens == null ? '' : info.summary_tokens);
    const _lvl = (info.level == null) ? 1 : info.level;
    div.setAttribute('data-level', _lvl);
    _ensureL2Pick(div);  // 949b: all levels selectable
    _ensureFoldScaffold(div, n);
    try {
      const _ft954 = info.distilled
        ? Math.round(((info.summary || '').length) / 4)
        : (info.summary_tokens != null ? info.summary_tokens : null);
      instrStop(id, _ft954);
    } catch (e) {}
    if (info.distilled) {  // 952b: tombstone styling + title row
      const _cb = div.querySelector('.compaction-body');
      if (_cb) _cb.style.opacity = '0.75';
      const _lb = div.querySelector('.clabel');
      if (_lb && !div.querySelector('.distill-badge')) {
        const s = document.createElement('span');
        s.className = 'distill-badge';
        s.style.cssText = 'margin-left:8px;color:#b08850;font-size:11px;';
        s.textContent = 'distilled';
        _lb.appendChild(s);
      }
      if (info.digest_title) {
        const hdr = div.querySelector('.compaction-header');
        if (hdr && !div.querySelector('.distill-title')) {
          const t = document.createElement('div');
          t.className = 'distill-title';
          t.style.cssText = 'font-size:11px;color:#8b949e;font-weight:bold;'
            + 'flex-basis:100%;text-align:center;order:-1;';
          t.textContent = info.digest_title;
          hdr.insertBefore(t, hdr.firstChild);  // 956: grid col 1/-1 via CSS
        }
      }
      const pick = div.querySelector('.l2-pick');
      if (pick) { pick.setAttribute('data-distilled','1'); pick.style.opacity = '1'; pick.style.background = '#21262d'; pick.style.borderColor = '#30363d'; }  // 968
      div.classList.add('collapsed');
    }
    if (cfg().auto_collapse) div.classList.add('collapsed');
    try { _renderSelfCheck('end-compaction'); } catch (e) {}
  }

  function foldedExpandBegin(barId) {
    const div = document.getElementById(barId);
    if (!div) {
      console.error('[expand] bar not found: ' + barId
        + ' -- refusing to leak turns into main chat');
      S.foldTarget = null;
      S.foldRedirect = false;
      return;
    }
    // Build the scaffold if a reload-built bar lacks it (no folded_count
    // known here; controls already say "show N" from creation if present).
    _ensureFoldScaffold(div, 0);
    const area = div.querySelector('.folded-area');
    S.foldTarget = area;
    S.foldRedirect = true;
    window._scrollLock813 = Date.now() + 30000;  // patch816: generous; expandEnd releases early
    try {  // patch817: pin bar position for restore at End
      var _sc817 = document.getElementById('chat');
      while (_sc817 && _sc817.scrollHeight <= _sc817.clientHeight + 20) _sc817 = _sc817.parentElement;
      window._pin817 = { sc: _sc817, bar: div, top: div.getBoundingClientRect().top };
    } catch (e) { window._pin817 = null; }
    area.innerHTML =
      '<div class="fold-subhead">folded turns'
      + '<span class="ctx-note">not in context \u00b7 free to view</span>'
      + '</div>';
  }

  function foldedExpandEnd(barId, count) {
    S.foldRedirect = false;
    S.foldTarget = null;
    setTimeout(function () { window._scrollLock813 = 0; }, 500);  // patch816: release after deferred scrolls settle
    requestAnimationFrame(function () {  // patch817: restore bar to its pre-expand viewport offset
      try {
        var p = window._pin817;
        if (p && p.sc && p.bar && document.body.contains(p.bar)) {
          p.sc.scrollTop += (p.bar.getBoundingClientRect().top - p.top);
        }
      } catch (e) {}
      window._pin817 = null;
    });
    const div = document.getElementById(barId);
    if (div) {
      div.setAttribute('data-folds-loaded', '1');
      div.setAttribute('data-real-count', count);  // patch815: ONE count
      const b = (div.closest('.compaction') || div).querySelector('.act-show-folded'); /* 1039d */
      if (b) {
        b.textContent = 'hide ' + count + ' original turns';
        b.setAttribute('data-shown', '1');
      }
    }
    try { _renderSelfCheck('fold-expand'); } catch (e) {}
  }

  // ── transcript builders ───────────────────────────────────────────────────
  function blockToText(el, expandTools) {
    if (el.classList.contains('msg-user')) return el.innerText.trim();
    if (el.classList.contains('msg-assistant')) return el.innerText.trim();
    if (el.classList.contains('think')) {
      if (el.classList.contains('empty')) return '';
      if (!expandTools && el.classList.contains('collapsed')) return '[thinking] (collapsed)';
      const body = el.querySelector('.think-body');
      const txt = body ? body.innerText.trim() : '';
      if (!txt) return '';
      return '[thinking]\n' + txt;
    }
    if (el.classList.contains('tool')) {
      const name = (el.querySelector('.tool-name') || {}).innerText || '(tool)';
      const status = (el.querySelector('.tool-status') || {}).innerText || '';
      let out = name.trim() + '  [' + status.trim() + ']';
      const collapsed = el.classList.contains('collapsed');
      if (expandTools || !collapsed) {
        const pres = el.querySelectorAll('.tool-body pre code');
        if (expandTools) {
          if (pres.length >= 1) out += '\n  arguments: ' + pres[0].innerText.trim();
          if (pres.length >= 2) out += '\n  output: ' + pres[1].innerText.trim();
        }
      }
      return out;
    }
    if (el.classList.contains('compaction')) {
      const lbl = (el.querySelector('.clabel') || {}).innerText || '(compaction)';
      if (!expandTools && el.classList.contains('collapsed')) return lbl.trim();
      const summ = el.querySelector('.summary');
      return lbl.trim() + (summ ? '\n' + summ.innerText.trim() : '');
    }
    if (el.classList.contains('lib-warning')) return '';
    return el.innerText.trim();
  }

  function buildTranscript(expandTools) {
    const chat = document.getElementById('chat');
    const parts = [];
    for (const ch of chat.children) {
      for (const inner of (ch.children.length ? ch.children : [ch])) {
        const t = blockToText(inner, expandTools);
        if (t) parts.push(t);
      }
    }
    return parts.join('\n\n');
  }

  function toggleAllBlocks(mode, types) {
    const wantExpanded = (mode === 'expand');
    const want = types && types.length ? types : ['tool', 'think'];
    const sel = [];
    if (want.includes('tool')) sel.push('.tool');
    if (want.includes('think')) sel.push('.think');
    if (want.includes('compaction')) sel.push('.compaction');
    if (sel.length) document.querySelectorAll(sel.join(', ')).forEach(el => {
      el.classList.toggle('collapsed', !wantExpanded);
      if (el.classList.contains('think')) syncThinkHeader(el);  /* 1062b */
    });
    if (want.includes('batch') || want.includes('tool')) {
      document.querySelectorAll('.batch-container').forEach(div => {
        const tools = div.querySelector('.batch-tools');
        const hdr = div.querySelector('.batch-header');
        if (wantExpanded) {
          div.classList.remove('collapsed');
          if (tools) tools.style.display = 'block';
          /* patch522: batch caret via CSS ::before - never innerText */
        } else {
          div.classList.add('collapsed');
          if (tools) tools.style.display = 'none';
          /* patch522: batch caret via CSS ::before - never innerText */
        }
      });
    }
  }

  // ── click routers ──────────────────────────────────────────────────────────
  function _closeMenus() {
    document.querySelectorAll('.msg-menu.open').forEach(m => {
      m.classList.remove('open');
      if (m.parentElement) m.parentElement.classList.remove('menu-open');
      if (m.parentElement) m.parentElement.classList.remove('pinned');
    });
    document.querySelectorAll('.menu-host').forEach(h => h.classList.remove('menu-host'));
  }
  window.jumpToSeq = function (seq) {
    // patch808: turn by data-seq; folded seq -> nearest covering bar (data-from)
    var el = document.querySelector('[data-seq="' + seq + '"]');
    if (!el) {
      var bars = document.querySelectorAll('[data-from]'), best = null;
      for (var i = 0; i < bars.length; i++) {
        var f = parseInt(bars[i].getAttribute('data-from') || '');
        if (!isNaN(f) && f <= seq) best = bars[i];
      }
      el = best;
    }
    if (!el) return false;
    try { el.scrollIntoView({ behavior: 'smooth', block: 'center' }); } catch (e) { el.scrollIntoView(); }
    el.classList.add('seq-flash');
    setTimeout(function () { el.classList.remove('seq-flash'); }, 1600);
    return true;
  };
  (function () {  // patch808: flash style, injected (no standalone css file)
    var st = document.createElement('style');
    st.textContent = '.seq-flash{outline:2px solid #d29922;outline-offset:2px;transition:outline-color 1.2s}';
    document.head.appendChild(st);
  })();
  function _turnIdOf(el) {
    const m = el.closest('.msg');
    return m ? m.getAttribute('data-turn-id') : null;
  }

  // Router 1: compaction bar (header toggle + fold buttons).
  document.addEventListener('click', function (e) {
    const hdr = e.target.closest('.compaction-header');
    if (hdr && !e.target.classList.contains('cbtn')) {
      const c = hdr.closest('.compaction');
      // patch148 (§6): the header toggle is ALWAYS allowed, even while the
      // summary streams — that is how the live summary is read as it builds
      // (patch 94). Only the fold-expand BUTTON is guarded (handled below),
      // because the folded raw turns it fetches don't exist until endCompaction.
      c.classList.toggle('collapsed');
      if (c.classList.contains('collapsed') && hdr.scrollIntoView)
        hdr.scrollIntoView({ block: 'nearest' });
      return;
    }
    if (e.target.classList.contains('act-show-folded')) {
      const bar = e.target.closest('.compaction');
      // patch148 (§6): the folded raw turns don't exist until the fold
      // completes (mark_out_of_context runs at endCompaction). Refuse the
      // fold-expand button while THIS bar is still streaming its summary.
      if (S.compactionDiv && bar === S.compactionDiv) {
        console.warn('[expand] fold-expand pressed while still streaming -- '
          + 'ignored until compaction completes');
        return;
      }
      const area = bar.querySelector('.folded-area');
      if (bar.getAttribute('data-folds-loaded') === '1' && area) {
        const shown = area.style.display !== 'none';
        if (shown) window._followBottom = false;  // patch819: user collapse != follow-to-bottom
        area.style.display = shown ? 'none' : 'block';
        const cnt = bar.getAttribute('data-real-count')
          || area.querySelectorAll('.msg-user,.msg-assistant,.tool,.think').length || '';  // patch819: count all folded turns, not just bubbles
        e.target.textContent = (shown ? 'show ' : 'hide ') + cnt + ' original turns';
        if (!/\d/.test(e.target.textContent))
          e.target.textContent = shown ? 'show original turns' : 'hide original turns';
        return;
      }
      const f = bar.getAttribute('data-from');
      const t = bar.getAttribute('data-to');
      const fromS = f === '' ? null : parseInt(f, 10);
      const toS = t === '' ? null : parseInt(t, 10);
      e.target.textContent = 'loading\u2026';
      if (window._bridgeCall) window._bridgeCall('expand_folded_range', [fromS, toS, bar.id]);
      return;
    }
    if (e.target.classList.contains('act-undo-fold')) {
      undoCompaction(e.target.closest('.compaction'));
      return;
    }
    if (e.target.classList.contains('act-export-disk') ||
        e.target.classList.contains('act-export-editor')) {
      const bar = e.target.closest('.compaction');
      const dest = e.target.classList.contains('act-export-editor') ? 'editor' : 'disk';
      const f = bar.getAttribute('data-from');
      const t = bar.getAttribute('data-to');
      const fromS = (f === '' || f == null) ? -1 : parseInt(f, 10);
      const toS = (t === '' || t == null) ? -1 : parseInt(t, 10);
      const sEl = bar.querySelector('.summary');
      const summary = sEl ? sEl.innerText : '';
      if (window._bridgeCall)
        window._bridgeCall('export_compaction', [bar.id, dest, fromS, toS, summary]);
      return;
    }
  });

  // patch415: per-turn copy. ONE walker (blockToText), second consumer (s6).
  // Visible honors .collapsed; All expands containers. Mode remembered per
  // session in window._copyMode.
  /* 1052 */ try { window._copyMode = window._copyMode || localStorage.getItem('cw_copyMode') || 'visible'; }
  catch (e) { window._copyMode = window._copyMode || 'visible'; }
  /* 1052 menu viewport clamp: after any menu opens, flip upward if it would overflow */
  document.addEventListener('click', function () {
    requestAnimationFrame(function () {
      document.querySelectorAll('.msg-menu').forEach(function (m) {
        if (!m.offsetParent) return;
        m.classList.remove('menu-up');
        var r = m.getBoundingClientRect();
        if (r.bottom > window.innerHeight - 4) m.classList.add('menu-up');
      });
    });
  }, true);
  function _copyText415(t) {
    function _fb() {
      const ta = document.createElement('textarea');
      ta.value = t; ta.style.cssText = 'position:fixed;left:-9999px';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy'); } catch (_e) {}
      ta.remove();
    }
    // patch415b: QWebEngine's clipboard API resolves but never lands the
    // write (probe-proven) - synchronous execCommand path, unconditionally.
    _fb();
  }
  function _turnBlocks415(msgEl) {
    // A turn = the owning user message through everything before the NEXT
    // user message. Bubbles/containers each live in an ANONYMOUS wrapper div
    // under #chat (probe 415b) - walk siblings at wrapper level, then flatten
    // each wrapper exactly like buildTranscript does.
    const chat = document.getElementById('chat');
    let w = msgEl;
    while (w.parentElement && w.parentElement !== chat) w = w.parentElement;
    function hasUser(x) {
      return !!(x.classList && x.classList.contains('msg-user')) ||
             !!(x.querySelector && x.querySelector('.msg-user'));
    }
    let start = w;
    while (start && !hasUser(start)) start = start.previousElementSibling;
    if (!start) start = w;
    const wrappers = [start];
    let n = start.nextElementSibling;
    while (n && !hasUser(n)) { wrappers.push(n); n = n.nextElementSibling; }
    const out = [];
    wrappers.forEach(function (ch) {
      const inner = ch.children && ch.children.length ? ch.children : [ch];
      for (let i = 0; i < inner.length; i++) out.push(inner[i]);
    });
    return out;
  }
  function _blockCopyText415(els, expand) {
    // LIVE elements only: a detached clone has no layout, so innerText
    // degrades to textContent and leaks display:none (collapsed) bodies.
    // Chrome is suppressed by hiding .msg-tools for the build's duration.
    const hidden = [];
    els.forEach(function (el) {
      (el.querySelectorAll ? el.querySelectorAll('.msg-tools') : []).forEach(function (x) {
        hidden.push([x, x.style.display]); x.style.display = 'none';
      });
    });
    let out;
    try {
      const parts = [];
      els.forEach(function (el) {
        if (!el.classList) { return; }
        /* 1131a seq prefix */
        try {
          var _sqEl = (el.closest && (el.closest('[data-seq]') || el.querySelector('[data-seq]')));
          var _sq = _sqEl && _sqEl.getAttribute('data-seq');
          if (_sq) parts.push('[seq ' + _sq + ']');
        } catch (e) {}
        // The wrapper flatten splits batch-container into its TWO halves
        // (jseval probe, patch419) - handle them, not the container.
        if (el.classList.contains('batch-header')) {
          const t = el.innerText.trim();
          if (t) parts.push(t);
          return;
        }
        if (el.classList.contains('batch-tools')) {
          // Live-element visibility: a collapsed batch's tools have no
          // layout (offsetParent null) - visible mode skips them, matching
          // the screen; all mode includes them regardless.
          if (!expand && el.offsetParent === null) return;
          el.querySelectorAll('.tool').forEach(function (tl) {
            const t = blockToText(tl, expand);
            if (t) parts.push(t);
          });
          return;
        }
        const t = blockToText(el, expand);
        if (t) parts.push(t);
      });
      out = parts.filter(Boolean).join('\n\n');
    } finally {
      hidden.forEach(function (h) { h[0].style.display = h[1]; });
    }
    return out;
  }
  // patch417: test seam for tools/jseval.py (CDP lives outside the IIFE).
  window._copy415 = { turn: _turnBlocks415, text: _blockCopyText415 };
  document.addEventListener('click', function (e) {
    const isC = e.target.matches('.act-copy');
    const isT = e.target.matches('.act-copyturn');
    const isM = e.target.matches('.act-copymode');
    if (!isC && !isT && !isM) return;
    e.stopPropagation(); e.preventDefault();
    if (isM) {
      window._copyMode = (window._copyMode === 'visible') ? 'all' : 'visible';
      try { localStorage.setItem('cw_copyMode', window._copyMode); } catch (e) {}
      try { window._bridge && window._bridge.set_ui_pref('copy_mode', window._copyMode); } catch (e) {}  /* 1058 */
      document.querySelectorAll('.act-copymode').forEach(function (x) {
        x.innerText = 'Mode: ' + window._copyMode;
      });
      return;
    }
    const bubble = e.target.closest('.msg, .think, .tool, .batch-header, .batch-tools');
    if (!bubble) return;
    const expand = (window._copyMode === 'all');
    const els = isT ? _turnBlocks415(bubble) : [bubble];
    const txt = _blockCopyText415(els, expand);
    _copyText415(txt);
    if (typeof _closeMenus === 'function') _closeMenus();
  }, true);

  // patch420: hover-open (unpinned) + container copy-menus + leave-close.
  // ONE open path: hover reuses the click handler (grey/flip logic), then
  // unmarks the pin. Containers get copy-only items (hide/delete needs turn
  // resolution - blocked on per-container stable IDs).
  const _COPY_MENU420 = _msgTools();  /* 1054: one builder, one design (fill site hides N/A items per host) */
  document.addEventListener('mouseover', function (e) {
    const c = e.target.closest('.think, .tool, .batch-header');
    if (c && !c.querySelector(':scope > .msg-tools') && !e.target.closest('.folded-area')) {
      c.insertAdjacentHTML('afterbegin', _COPY_MENU420);
    }
    const d = e.target.closest('.msg-tools .dots');
    if (d) {
      const menu = d.parentElement.querySelector('.msg-menu');
      if (menu && !menu.classList.contains('open')) {
        d.click();
        if (menu.classList.contains('open')) {
          menu.dataset.pin = '0';
          menu.parentElement.classList.remove('pinned');
        }
      }
      return;
    }
    const open = document.querySelector('.msg-menu.open');
    if (open && open.dataset.pin !== '1') {
      const host = open.closest('.msg, .think, .tool, .batch-header') || open.parentElement;
      if (host && !host.contains(e.target)) _closeMenus();
    }
  });

  // Router 2: hover-menu (hide/delete) + structural toggles + code-block btns.
  document.addEventListener('click', function (e) {
    if (e.target.matches('.msg-tools .dots')) {
      // patch225: no menu inside an unfolded compaction — folded turns
      // are already out of context; hide/restore there is meaningless.
      if (e.target.closest('.folded-area')) { _closeMenus(); e.stopPropagation(); return; }
      const menu = e.target.parentElement.querySelector('.msg-menu');
      const wasOpen = menu.classList.contains('open');
      // patch420e: click on a hover-opened (unpinned) menu PINS it instead
      // of toggling closed; click on a pinned one still toggles closed.
      if (wasOpen && menu.dataset.pin !== '1') {
        menu.dataset.pin = '1';
        menu.parentElement.classList.add('pinned');
        e.stopPropagation();
        return;
      }
      _closeMenus();
      if (!wasOpen) {
        // patch224: grey the item that doesn't apply to this turn's
        // current state. dropped turn -> can't hide; active -> can't restore.
        const _thostEl = menu.closest('[data-turn-id]') || e.target.closest('[data-turn-id]');  /* 1062b: works on think/tool hosts */
        const _dropped = !!(_thostEl && _thostEl.classList.contains('turn-dropped'));
        const _pinned = !!(_thostEl && _thostEl.classList.contains('turn-pinned'));
        const _ts = menu.querySelector('.act-turnstate');
        if (_ts) {
          _ts.textContent = _dropped ? 'Restore turn' : 'Drop turn';
          _ts.classList.toggle('disabled', !_thostEl);
        }
        const _pi = menu.querySelector('.act-pin');
        if (_pi) {
          _pi.textContent = _pinned ? 'Unpin turn' : 'Pin turn';
          _pi.classList.toggle('disabled', !_thostEl);
        }
        try {
          const _host = menu.closest('[data-turn-id]');
          const _si = menu.querySelector('.seqinfo');
          if (_host && _si) {
            const _sq = _host.getAttribute('data-seq');
            /* 1054: never show the raw hex id; seq or a pending note */
            _si.textContent = (_sq != null && _sq !== '') ? ('seq ' + _sq + ' \u2192 inspector') : 'seq pending';
            _si.classList.toggle('disabled', !(_sq != null && _sq !== ''));
            _si.onclick = (_sq != null && _sq !== '') ? function () {
              try { window._bridge && window._bridge.focus_inspector_seq(parseInt(_sq, 10)); } catch (e) {}
            } : null;
          }
        } catch (e) {}
        try {  /* 1062b: seq via parent turn for think/tool hosts */
          const _si2 = menu.querySelector('.seqinfo');
          if (_si2 && _thostEl && !_si2.textContent) {
            const _sq2 = _thostEl.getAttribute('data-seq');
            if (_sq2 != null && _sq2 !== '') _si2.textContent = 'seq ' + _sq2 + ' \u2192 inspector';
          }
        } catch (e) {}
        try {  /* 1061: thinking item - one state-dependent label, .item styling */
          const _thost = menu.closest('.think');
          const _dt = menu.querySelector('.act-dropthink');
          if (_dt) {
            if (_thost) {
              const _isDropped = _thost.classList.contains('think-dropped');
              const _gstrip = !!cfg().strip_thinking;  /* 1065: always actionable; hint in label */
              _dt.textContent = _isDropped ? (_gstrip ? 'Restore to prompt (override strip)' : 'Restore to prompt') : 'Drop from prompt';
              _dt.classList.toggle('disabled', !_thost.getAttribute('data-think-for'));
              _dt.style.display = '';
            } else { _dt.style.display = 'none'; }
          }
        } catch (e) {}
        try {  /* 1061: copy-mode label sync at open (constant bakes 'visible') */
          const _cm = menu.querySelector('.act-copymode');
          if (_cm) _cm.innerText = 'Mode: ' + (window._copyMode || 'visible');
        } catch (e) {}
        // patch226: open downward by default; flip up if the menu would
        // spill past #chat's bottom edge (last short message was clipped).
        menu.classList.remove('flip-up');
        menu.classList.add('open');
        menu.dataset.pin = '1';                       // patch420: click = pinned
        menu.parentElement.classList.add('menu-open');
        menu.parentElement.classList.add('pinned');
        // patch420c: lift host + its top-level wrapper out of paint order.
        const _mh = menu.closest('.msg, .think, .tool, .batch-header');
        if (_mh) {
          _mh.classList.add('menu-host');
          let _mw = _mh; const _mc = document.getElementById('chat');
          while (_mw.parentElement && _mw.parentElement !== _mc) _mw = _mw.parentElement;
          _mw.classList.add('menu-host');
        }
        try {
          const _mr = menu.getBoundingClientRect();
          // #chat is the inner CONTENT element (its .bottom is the bottom of
          // the whole transcript), so clip against the real visible viewport:
          // the window, tightened by the scroll-parent's visible bottom.
          let _limit = window.innerHeight || document.documentElement.clientHeight;
          const _chat = document.getElementById('chat');
          const _sp = _chat && _chat.parentElement;
          if (_sp) {
            const _spb = _sp.getBoundingClientRect().bottom;
            if (_spb && _spb < _limit) _limit = _spb;
          }
          if (_mr.bottom > _limit - 4) menu.classList.add('flip-up');
        } catch (_e) {}
      }
      e.stopPropagation();
      return;
    }
    if (e.target.matches('.msg-menu .act-delturn')) {  /* 1133 delete-turn */
      const _did = _turnIdOf(e.target);
      _closeMenus();
      if (_did) window.location.href = 'craftwerk://delete/' + encodeURIComponent(_did);
      e.stopPropagation();
      return;
    }
    if (e.target.matches('.msg-menu .act-redact')) {  /* 1132 redact */
      _closeMenus();
      var _sec = window.prompt('Paste the exact text to redact (e.g. a leaked key).\nEvery occurrence in the whole history is permanently replaced.\nMin 8 chars:');
      if (_sec && _sec.length >= 8) {
        window.location.href = 'craftwerk://redact/' + encodeURIComponent(_sec);
      } else if (_sec !== null) {
        alert('Too short (min 8 chars) - a global sweep for a short string would hit unrelated content.\nFor a short value like a PIN, use Delete turn on the message instead.');
      }
      e.stopPropagation();
      return;
    }
    if (e.target.matches('.msg-menu .act-drop')) {  /* 1075: act-hide leg dead since 1062b (act-turnstate is live path) */
      // patch219: no dropping inside an unfolded compaction (those turns are
      // already in_context=0; would desync coverage). §3.6 guard.
      if (e.target.closest('.folded-area')) { _closeMenus(); e.stopPropagation(); return; }
      if (e.target.classList.contains('disabled')) {
        _closeMenus(); e.stopPropagation(); return; }
      const id = _turnIdOf(e.target);
      _closeMenus();
      if (id) {
        const bubble = e.target.closest('.msg');
        if (bubble) bubble.remove();
        window.location.href = 'craftwerk://drop/' + encodeURIComponent(id);
      }
      e.stopPropagation();
      return;
    }
    _closeMenus();
    if (e.target.matches('.batch-header')) {
      const div = e.target.closest('.batch-container');
      const toolsDiv = div.querySelector('.batch-tools');
      const isCollapsed = div.classList.toggle('collapsed');
      toolsDiv.style.display = isCollapsed ? 'none' : 'block';
      /* patch522: batch caret via CSS ::before - never innerText */
      return;
    }
    if (e.target.closest('.think-header')) {  /* 1061 */
      const div = e.target.closest('.think');
      div.classList.toggle('collapsed');
      if (div.classList.contains('collapsed')) {
        const h = e.target.closest('.think-header');
        if (h && h.scrollIntoView && Date.now() >= (window._scrollLock813 || 0)) h.scrollIntoView({ block: 'nearest' });  // patch814
      }
      return;
    }
    const _tsClick = e.target.closest('.act-turnstate');
    if (_tsClick && !_tsClick.classList.contains('disabled')) {  /* 1062b */
      const host = _tsClick.closest('[data-turn-id]');
      if (host && !_tsClick.closest('.folded-area')) {  /* patch219 guard preserved */
        const id = host.getAttribute('data-turn-id');
        const dropped = host.classList.contains('turn-dropped');
        if (dropped) { _ungreyTurn(id); window.location.href = 'craftwerk://show/' + encodeURIComponent(id); }
        else { _greyTurn(id); window.location.href = 'craftwerk://hide/' + encodeURIComponent(id); }
      }
      _closeMenus();
      return;
    }
    const _piClick = e.target.closest('.act-pin');
    if (_piClick && !_piClick.classList.contains('disabled')) {  /* 1062b */
      const host = _piClick.closest('[data-turn-id]');
      if (host) {
        const on = !host.classList.contains('turn-pinned');
        try { window._bridge && window._bridge.set_turn_pinned(host.getAttribute('data-turn-id'), on); } catch (e) {}
        window.applyPinnedState(host.getAttribute('data-turn-id'), on);
      }
      _closeMenus();
      return;
    }
    const _dt1060 = e.target.closest('.act-dropthink');
    if (_dt1060) {  /* 1060: menu Drop/Restore thinking */
      const div = _dt1060.closest('.think');
      if (div && div.getAttribute('data-think-for') && !_dt1060.classList.contains('disabled'))
        _setThinkDropped(div, !div.classList.contains('think-dropped'));
      _closeMenus();
      return;
    }
    if (e.target.classList.contains('act-unevict')) {  // r-053: before the header's collapse toggle
      const t = e.target.closest('.tool');
      if (t && window._bridgeCall) window._bridgeCall('restore_evicted_tool', [t.id]);
      e.target.textContent = 'restoring\u2026';
      return;
    }
    const toolHeader = e.target.closest('.tool-header');
    if (toolHeader) {
      const t = toolHeader.closest('.tool');
      t.classList.toggle('collapsed');
      if (t.classList.contains('collapsed') && toolHeader.scrollIntoView)
        toolHeader.scrollIntoView({ block: 'nearest' });
      return;
    }
    if (e.target.matches('.collapse-btn')) {
      const code = e.target.closest('pre').querySelector('code');
      if (code.style.display === 'none') {
        code.style.display = 'block';
        e.target.innerText = '\u25bc Collapse';
      } else {
        code.style.display = 'none';
        e.target.innerText = '\u25b6 Expand';
      }
      return;
    }
    if (e.target.matches('.copy-btn')) {
      const code = e.target.closest('pre').querySelector('code');
      // patch189: navigator.clipboard is undefined on QWebEngine's non-secure
      // origin -> the .then() threw and nothing copied. Fall back to execCommand.
      const _ok = () => {
        e.target.innerText = '\u2713 Copied!';
        e.target.style.color = '#3fb950';
        setTimeout(() => {
          e.target.innerText = '\ud83d\udccb Copy';
          e.target.style.color = '#8b949e';
        }, 2000);
      };
      const _fallback = () => {
        try {
          const r = document.createRange(); r.selectNodeContents(code);
          const sel = window.getSelection(); sel.removeAllRanges(); sel.addRange(r);
          document.execCommand('copy'); sel.removeAllRanges(); _ok();
        } catch (err) {}
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(code.innerText).then(_ok).catch(_fallback);
      } else {
        _fallback();
      }
    }
  });

  function _ensureHiddenStyle() {
    if (document.getElementById('dropped-turn-style')) return;
    var s = document.createElement('style');
    s.id = 'dropped-turn-style';
    s.textContent =
      '.turn-dropped:not(.msg) { opacity:0.55; filter:grayscale(0.7); }' +
      '.msg.turn-dropped > *:not(.msg-tools):not(.dropped-note) { opacity:0.55; filter:grayscale(0.7); }' +
      '.msg-menu .item.disabled { opacity:0.4; pointer-events:none; cursor:default; }' +
      '.msg-menu.flip-up { top:auto; bottom:18px; }' +
      '.msg.turn-dropped { color: #6e7681; }' +
      '.turn-dropped .dropped-note{display:inline-block;margin:2px 8px 4px 0;' +
      'font-size:10px;color:#b0883b;font-weight:bold;}';
    document.head.appendChild(s);
  }
  function _greyTurn(id) {
    _ensureHiddenStyle();
    var nodes = document.querySelectorAll('[data-turn-id="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
    if (!nodes.length) return;
    nodes.forEach(function (el) {
      el.classList.add('turn-dropped');
      if (!el.querySelector(':scope > .dropped-note')) {
        var n = document.createElement('div');
        n.className = 'dropped-note';
        n.textContent = 'dropped';
        el.insertBefore(n, el.firstChild);
      }
    });
  }
  window._greyTurn = _greyTurn;
  function _ungreyTurn(id) {
    var nodes = document.querySelectorAll('[data-turn-id="' + (window.CSS && CSS.escape ? CSS.escape(id) : id) + '"]');
    nodes.forEach(function (el) {
      el.classList.remove('turn-dropped');
      var n = el.querySelector(':scope > .dropped-note');
      if (n) n.remove();
    });
  }
  window._ungreyTurn = _ungreyTurn;

  // ── dispatch seam (single documented entry; legacy hooks delegate here) ───
  // renderEvent(type, data) is the ONE place that maps an event name to a
  // render action. The window.* hooks below remain (Python calls them
  // unchanged) but each is a thin delegate. Next session's _renderSelfCheck /
  // _renderTrace hang off this one function — nothing else changes.
  const DISPATCH = {
    user:           (d) => appendUser(d.text, d.id),
    assistant_start:(d) => { if (d && d.id) S.pendingAssistantId = d.id; startAssistant(); },
    chunk:          (d) => appendChunk(d.text),
    think_chunk:    (d) => appendThinkChunk(d.text),
    finish_thinking:()  => finishThinking(),
    stamp_assistant:(d) => stampLastAssistant(d.id),
    batch_start:    (d) => startBatch(d.count, d.names),
    batch_end:      (d) => endBatch(d.count),
    tool_start:     (d) => startTool(d.id, d.name, d.args),
    tool_args:      (d) => updateToolArgs(d.id, d.raw_args),
    tool_end:       (d) => endTool(d.id, d.is_err, d.out),
    system:         (d) => appendSystem(d.html),
    compaction_start:(d)=> startCompaction(d.folded_count),
    compaction_progress:(d) => compactionProgress(d.chars, d.delta),
    compaction_end:(d)  => endCompaction(d.info || d),
  };
  function renderEvent(type, data) {
    const fn = DISPATCH[type];
    if (_renderTrace) {
      console.log('[render-trace] ' + type + ' ' + _shape(data));
    }
    if (!fn) { console.warn('[render] unknown event: ' + type); return; }
    try { fn(data || {}); }
    catch (e) { console.error('[render] event ' + type + ' failed', e); }
  }

  // ── public surface: exactly the window.* names the Python side calls ──────
  // (Signatures unchanged from the inline version. Do not rename — chat.py /
  // agent_controller.py call these by name.)
  window.renderEvent          = renderEvent;
  window._renderSelfCheck     = _renderSelfCheck;
  window._setRenderTrace      = _setRenderTrace;
  Object.defineProperty(window, '_renderTrace', {
    get: function () { return _renderTrace; },
    set: function (v) { _renderTrace = !!v; }, configurable: true });
  window.appendUser           = appendUser;
  window.startAssistant       = startAssistant;
  window.appendChunk          = appendChunk;
  window.appendThinkChunk     = appendThinkChunk;
  window.stampLastAssistant   = stampLastAssistant;
  window.finishThinking       = finishThinking;
  window.startBatch           = startBatch;
  window.endBatch             = endBatch;
  window.startTool            = startTool;
  window.updateToolArgs       = updateToolArgs;
  // r-053: an evicted container wears a badge naming what it freed, with a restore action
  function evictedBadge(el, stub) {
    var hdr = el && el.querySelector('.tool-header');
    if (!hdr) return;
    clearEvictedBadge(el);
    var m = /~?(\d+k?) tok reclaimed/.exec(String(stub || ''));
    var b = document.createElement('span');
    b.className = 'evicted-badge';
    b.innerHTML = 'evicted' + (m ? ' \u00b7 ' + m[1] + ' tok reclaimed' : '') +
      ' <button class="cbtn act-unevict" title="Put the full output back into the model\u2019s context;' +
      ' the next send pays its tokens.">restore</button>';
    hdr.appendChild(b);
  }
  function clearEvictedBadge(el) {
    var b = el && el.querySelector('.evicted-badge');
    if (b) b.remove();
  }
  window.evictedBadge = evictedBadge;
  function markToolEvicted(id, stub) {
    var el = document.getElementById(id);
    if (!el) return;
    try { instrStop(id, null); } catch (e) {}
    var status = el.querySelector('.tool-status');
    if (status) { status.textContent = 'done'; status.classList.add('ok'); }
    var outNode = el.querySelector('.tool-output');
    if (outNode) { outNode.textContent = String(stub || '[evicted]'); }
    el.classList.add('tool-evicted');
    el.classList.add('collapsed');
    evictedBadge(el, stub);
  }
  window.markToolEvicted      = markToolEvicted;
  function markToolRestored(id, content) {
    var el = document.getElementById(id);
    if (!el) return;
    var outNode = el.querySelector('.tool-output');
    if (outNode) { outNode.textContent = String(content || ''); }
    el.classList.remove('tool-evicted');
    el.classList.add('collapsed');
    clearEvictedBadge(el);
  }
  window.markToolRestored     = markToolRestored;
  function clearChat() {
    var c = document.getElementById('chat');
    if (c) c.innerHTML = '';
    try { if (window.S) { S.assistantDiv = null; S.compactionDiv = null; } } catch (e) {}
  }
  window.clearChat            = clearChat;
  window.endTool              = endTool;
  window.appendSystem         = appendSystem;
  window.setCompactionStatus  = setCompactionStatus;
  window.jumpToLastCompaction = jumpToLastCompaction;
  window.startSkill           = startSkill;
  window.endSkill             = endSkill;
  window.startCompaction      = startCompaction;
  window.compactionProgress   = compactionProgress;
  window.compactionPP         = compactionPP;
  window.endCompaction        = endCompaction;
  window.jumpToCompaction     = jumpToCompaction;
  window.compactionJumpLine   = compactionJumpLine;
  window.setFoldPreview       = setFoldPreview;
  window.foldedExpandBegin    = foldedExpandBegin;
  window.foldedExpandEnd      = foldedExpandEnd;
  window.renderSummaryNode    = renderSummaryNode;
  window.rerenderSummaries    = rerenderSummaries;
  window.rerenderMarkdown     = rerenderMarkdown;
  window.setOutputPreview     = setOutputPreview;
  window.setInstrConfig       = (c) => { try { Object.assign(window.craftwerkConfig, c || {}); } catch (e) {} };
  window.instrStart           = instrStart;
  window.instrTokens          = instrTokens;
  window.instrStop            = instrStop;
  window.getTranscript        = () => buildTranscript(false);
  window.getFullTranscript    = () => buildTranscript(true);
  window.toggleAllBlocks      = toggleAllBlocks;
  // _foldHost kept on window for any external reader (its rule now lives here).
  window._foldHost            = _foldHost;
})();

  // patch229: sticky hover dots. The .msg-tools is absolute top:2px on the
  // bubble; on a tall message scrolled past its top, the dots vanish above the
  // viewport. While hovered, offset .msg-tools so it rides the visible top edge.
  // One bubble at a time, rAF-throttled, cleared on leave. No global listener.
  (function _installStickyDots() {
    var _activeMsg = null, _raf = 0;
    function _vpTop() {
      // visible top boundary: the chat scroll-parent's top edge if it
      // sits below the window top, else the window top (0).
      try {
        var chat = document.getElementById('chat');
        var sp = chat && chat.parentElement;
        if (sp) {
          var r = sp.getBoundingClientRect();
          return r.top > 0 ? r.top : 0;
        }
      } catch (e) {}
      return 0;
    }
    function _reposition() {
      _raf = 0;
      var msg = _activeMsg;
      if (!msg) return;
      var tools = msg.querySelector(':scope > .msg-tools');
      if (!tools) return;
      var mr = msg.getBoundingClientRect();
      var top = _vpTop();
      // how far the bubble top is above the visible top:
      var hidden = top - mr.top;
      if (hidden > 2 && mr.bottom > top + 24) {
        // ride down to 1px below the visible top edge; never past the
        // bubble bottom (leave 24px). Raise + solidify so it stays a
        // clickable target over the message text below it.
        var off = Math.min(hidden + 3, mr.height - 24);
        tools.style.top = off + 'px';
        tools.style.zIndex = '5';
      } else {
        tools.style.top = '';
        tools.style.zIndex = '';
      }
    }
    function _schedule() {
      if (!_raf) _raf = requestAnimationFrame(_reposition);
    }
    // capture=true catches scroll on ANY ancestor scroller; passive;
    // _reposition early-returns when nothing is hovered, so idle = free.
    window.addEventListener('scroll', _schedule, { capture: true, passive: true });
    document.addEventListener('mouseover', function (e) {
      var msg = e.target.closest ? e.target.closest('.msg') : null;
      if (msg === _activeMsg) return;
      if (_activeMsg) {
        var pt = _activeMsg.querySelector(':scope > .msg-tools');
        if (pt) { pt.style.top = ''; pt.style.zIndex = ''; }
      }
      _activeMsg = msg;
      if (msg) _schedule();
    }, true);
    document.addEventListener('mouseout', function (e) {
      // only act when leaving the active bubble entirely
      if (!_activeMsg) return;
      var to = e.relatedTarget;
      if (to && _activeMsg.contains(to)) return;
      var pt = _activeMsg.querySelector(':scope > .msg-tools');
      if (pt) { pt.style.top = ''; pt.style.zIndex = ''; }
      _activeMsg = null;
    }, true);
  })();

