// ==UserScript==
// @name         Claude Usage Trend (new-session advisor)
// @namespace    craftwerk.tools
// @version      0.1
// @description  Sample claude.ai usage %, track growth rate + its slope; advise when a fresh session pays off.
// @match        https://claude.ai/*
// @grant        none
// ==/UserScript==
(() => {
  const KEY = "cw_usage_samples", MAX = 200, POLL_MS = 60_000, SLOPE_WARN = 0.15;
  const load = () => JSON.parse(localStorage.getItem(KEY) || "[]");
  const save = (s) => localStorage.setItem(KEY, JSON.stringify(s.slice(-MAX)));

  function readUsage() {
    // usage settings view renders "NN%" figures; take the max visible percent
    const m = [...document.body.innerText.matchAll(/(\d{1,3})\s*%/g)]
      .map(x => +x[1]).filter(v => v <= 100);
    return m.length ? Math.max(...m) : null;
  }
  function slope(pts) { // least squares over (ts, v)
    const n = pts.length; if (n < 3) return 0;
    const xs = pts.map(p => p.ts / 60000), ys = pts.map(p => p.v);
    const mx = xs.reduce((a,b)=>a+b)/n, my = ys.reduce((a,b)=>a+b)/n;
    let num = 0, den = 0;
    for (let i = 0; i < n; i++) { num += (xs[i]-mx)*(ys[i]-my); den += (xs[i]-mx)**2; }
    return den ? num/den : 0; // %-points per minute
  }
  function badge(text, warn) {
    let b = document.getElementById("cw-usage-badge");
    if (!b) {
      b = document.createElement("div"); b.id = "cw-usage-badge";
      b.style.cssText = "position:fixed;bottom:12px;right:12px;z-index:99999;" +
        "font:12px monospace;padding:6px 10px;border-radius:8px;opacity:.85;" +
        "background:#1a1a2e;color:#9ecbff;pointer-events:none";
      document.body.appendChild(b);
    }
    b.textContent = text;
    b.style.background = warn ? "#4a1a1a" : "#1a1a2e";
    b.style.color = warn ? "#ffb3b3" : "#9ecbff";
  }
  function tick() {
    const v = readUsage(); if (v === null) return;
    const s = load(); const last = s[s.length - 1];
    if (!last || last.v !== v) { s.push({ ts: Date.now(), v }); save(s); }
    const recent = s.filter(p => Date.now() - p.ts < 3 * 3600_000);
    const rates = [];               // first derivative: burn per interval
    for (let i = 1; i < recent.length; i++)
      rates.push({ ts: recent[i].ts, v: (recent[i].v - recent[i-1].v) /
        Math.max(1, (recent[i].ts - recent[i-1].ts) / 60000) });
    const accel = slope(rates.slice(-10));   // second derivative: "getting steeper"
    const burn = rates.length ? rates[rates.length-1].v : 0;
    const warn = accel > SLOPE_WARN;
    badge(`usage ${v}% | burn ${burn.toFixed(2)}%/min | trend ${accel >= 0 ? "+" : ""}${accel.toFixed(3)}` +
          (warn ? " | NEW SESSION ADVISED" : ""), warn);
  }
  setInterval(tick, POLL_MS); tick();
})();
