"""Measure what an LLM preset reaches on this machine: the context llama-server fits, prefill and decode speed.

Results live in one file per machine under ~/.config/craftwerk/bench, one JSON row per server start, so a row read
on another GPU or RAM size never passes as this machine's. A run starts its own llama-server on a spare port and
needs the GPU alone: the app stops its live server first and starts it again after.

    python -m craftwerk.bench machine
    python -m craftwerk.bench show [--preset NAME]
    python -m craftwerk.bench run --preset NAME [--mode measure|target|ladder] [--target TOKENS]
                                  [--set key=value ...] [--fills 8000,100000] [--image PNG] [--force]
"""

import argparse
import base64
import json
import re
import shlex
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

BENCH_DIR = Path.home() / ".config" / "craftwerk" / "bench"
PORT = 8091
LADDER = (0, 6, 12, 99)
FILLS = (8000, 100000)
MAX_LAYERS = 64  # past every MoE model's layer count: n_cpu_moe at this value keeps all experts in RAM
SETTING_KEYS = (
    "n_cpu_moe",
    "moe_cache_mib",
    "cache_type_k",
    "cache_type_v",
    "vision",
    "spec_type",
    "n_ubatch",
    "lazy_mode",
    "mmproj_offload",
    "image_max_tokens",
)
_DROP = {"--ctx-size": 1, "-c": 1, "--host": 1, "--port": 1, "--log-file": 1, "--fit": 1}


def _out(cmd):
    """stdout and stderr of a short command, or '' when it cannot run."""
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        return (r.stdout or "") + (r.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""


def machine():
    """This machine as the store keys it: GPU, VRAM, RAM and CPU; the llama.cpp build rides each row instead."""
    gpu = [
        l
        for l in _out(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]).splitlines()
        if "," in l
    ]
    name, vram = [x.strip() for x in gpu[0].split(",", 1)] if gpu else ("no GPU", "0")
    info = Path("/proc/meminfo").read_text() if Path("/proc/meminfo").exists() else ""
    kb = re.search(r"MemTotal:\s+(\d+)", info)
    cpuinfo = Path("/proc/cpuinfo").read_text() if Path("/proc/cpuinfo").exists() else ""
    cpu = re.search(r"model name\s*:\s*(.+)", cpuinfo)
    ram = round(int(kb.group(1)) / 1024 / 1024) if kb else 0
    vram_gb = round(int(vram) / 1024) if vram.isdigit() else 0
    return {
        "id": f"{name} {vram_gb}GB, {ram}GB RAM",
        "gpu": name,
        "vram_gb": vram_gb,
        "ram_gb": ram,
        "cpu": cpu.group(1).strip() if cpu else "",
    }


def store_path(machine_id):
    return BENCH_DIR / (re.sub(r"[^A-Za-z0-9]+", "-", machine_id).strip("-").lower() + ".jsonl")


def append(row):
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    with open(store_path(row["machine"]), "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")


def _when(row):
    """A row's time as an aware datetime, so rows written in different offsets order right; none sorts first."""
    try:
        t = datetime.fromisoformat(str(row.get("ts")))
        return t if t.tzinfo else t.astimezone()
    except ValueError:
        return datetime.min.replace(tzinfo=datetime.now().astimezone().tzinfo)


def rows(preset=None, machine_id=None):
    """The rows of this machine, oldest first by their time, never by their place in the file; of one preset."""
    p = store_path(machine_id or machine()["id"])
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        if preset is None or r.get("preset") == preset:
            out.append(r)
    return sorted(out, key=_when)


def settings_of(params):
    """The parameters that change what fits, as strings, so a row matches the Settings it was measured with."""
    out = {k: str(params[k]) for k in SETTING_KEYS if params.get(k) is not None}
    if str(out.get("mmproj_offload", "")).lower() in ("off", "false", "0") or out.get("vision") == "off":
        out.pop("mmproj_offload", None)  # the encoder on the CPU, as older rows ran, or none at all
    if out.get("image_max_tokens") in ("0", "0.0") or out.get("vision") == "off":
        out.pop("image_max_tokens", None)  # the model's own cap, as older rows ran
    return out


def fitted_ctx(preset, params, machine_id=None):
    """The newest measured context of this preset with these settings on this machine: (tokens, row), or None."""
    want = settings_of(params)
    for r in reversed(rows(preset, machine_id)):
        if r.get("n_ctx_fit") and r.get("settings") == want and not r.get("error"):
            return r["n_ctx_fit"], r
    return None


def safe_ctx(fit):
    """A context a little below a fitted one, on an 8192 step: --fit chooses about 3k apart between starts."""
    return max(8192, (int(fit) - 4096) // 8192 * 8192)


def apply_row(preset, row):
    """Save a measured row's settings and its safe context as the preset's Settings values -> the values saved."""
    from craftwerk.ui_qt.shared import model_overrides as mo

    vals = mo.merged_params(preset)
    vals.update(row.get("settings") or {})
    vals["n_ctx"] = safe_ctx(row["n_ctx_fit"])
    flags_off = mo.load_override(preset).get("flags_off")
    if flags_off:
        vals["flags_off"] = flags_off
    mo.save_override(preset, vals)
    return vals


def _params(preset, overrides):
    from craftwerk.ui_qt.shared import model_overrides as mo

    data = mo.load_base(preset)
    if data is None:
        raise ValueError(f"no preset named {preset!r} in {mo.MODELS_DIR}")
    params = mo.merged_params(preset, data)
    params.update(overrides or {})
    return mo, data, params


def build_command(preset, overrides=None, port=PORT):
    """(argv, work_dir, params) of the preset's server on the bench port, its context left to --fit."""
    mo, data, params = _params(preset, overrides)
    toks = shlex.split(mo.render_command(preset, data, params=params))
    argv, i = [], 0
    while i < len(toks):
        if toks[i] in _DROP:
            i += 1 + _DROP[toks[i]]
            continue
        argv.append(toks[i])
        i += 1
    argv += ["--host", "127.0.0.1", "--port", str(port), "--fit", "on"]
    return argv, str(params.get("work_dir") or "."), params


def build_of(argv, work_dir):
    exe = argv[0] if Path(argv[0]).is_absolute() else str(Path(work_dir) / argv[0])
    m = re.search(r"build (\d+)", _out([exe, "--version"]))
    return m.group(1) if m else ""


def live_servers():
    """Process ids of llama-server processes running now: a run beside one measures a shared GPU."""
    return [int(p) for p in _out(["pgrep", "-x", "llama-server"]).split() if p.isdigit()]


def _http(port, path, body=None, timeout=1800):
    url = f"http://127.0.0.1:{port}{path}"
    req = urllib.request.Request(
        url, json.dumps(body).encode() if body is not None else None, {"Content-Type": "application/json"}
    )
    return json.loads(urllib.request.urlopen(req, timeout=timeout).read())


def _wait(proc, port, timeout=900):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if proc.poll() is not None:
            return False
        try:
            if _http(port, "/health", timeout=3).get("status") == "ok":
                return True
        except Exception:
            pass
        time.sleep(1)
    return False


PROMPT = "distinct"  # rows filled from text that never repeats carry this; older rows repeated one file
ASK = "\n\nSummarize the code above in three sentences."


def _sources():
    """Text that never repeats, in a fixed order: craftwerk's own source, then the Python standard library. One file
    repeated kept the embedding and expert rows it touched cached and let the draft head guess the answer, so it
    read prefill up to seven times and decode up to twice what a real chat reads."""
    import sysconfig

    for root in (Path(__file__).parent, Path(sysconfig.get_paths()["stdlib"])):
        yield from sorted(root.rglob("*.py"))


def _filler(port, want):
    """At least want tokens of distinct text, tokenized by the server under test in chunks of about 200 KB."""
    toks, chunk = [], []
    for f in _sources():
        if len(toks) >= want:
            break
        try:
            chunk.append(f.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        if sum(map(len, chunk)) > 200_000:
            toks += _http(port, "/tokenize", {"content": "\n".join(chunk)})["tokens"]
            chunk = []
    if chunk and len(toks) < want:
        toks += _http(port, "/tokenize", {"content": "\n".join(chunk)})["tokens"]
    return toks


def _complete(port, toks):
    prompt = _http(port, "/detokenize", {"tokens": toks})["content"] + ASK
    return _http(port, "/completion", {"prompt": prompt, "n_predict": 256, "temperature": 0.6, "cache_prompt": False})


def measure(preset, overrides=None, fills=FILLS, image=None, port=PORT, log=print):
    """Start the preset's server with --fit, read the context it chose, prefill each fill and decode 256 tokens."""
    argv, work_dir, params = build_command(preset, overrides, port)
    m = machine()
    row = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "machine": m["id"],
        "build": build_of(argv, work_dir),
        "preset": preset,
        "settings": settings_of(params),
        "n_ctx_fit": None,
        "vision": None,
        "vram_mib": None,
        "fills": [],
        "image": None,
        "error": None,
        "prompt": PROMPT,
    }
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            row["error"] = f"port {port} is in use"
            append(row)
            return row
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    logf = BENCH_DIR / "last-server.log"
    log(f"start {preset} {json.dumps(row['settings'])}")
    proc = subprocess.Popen(
        argv + ["--log-file", str(logf)],
        cwd=work_dir,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        if not _wait(proc, port):
            tail = logf.read_text(errors="replace").splitlines()[-3:] if logf.exists() else []
            row["error"] = "the server did not start: " + " | ".join(t.strip()[:160] for t in tail)
        else:
            props = _http(port, "/props")
            row["n_ctx_fit"] = (props.get("default_generation_settings") or {}).get("n_ctx")
            row["vision"] = bool((props.get("modalities") or {}).get("vision"))
            row["vram_mib"] = (
                _out(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"]).strip().splitlines()
                or [None]
            )[0]
            log(f"fits {row['n_ctx_fit']} tokens")
            sizes = [min(int(want), (row["n_ctx_fit"] or 0) - 600) for want in fills]
            sizes = [n for n in sizes if n >= 1000]
            base = _filler(port, sum(sizes) + 2000) if sizes else []
            if base:
                _complete(port, base[-2000:])  # warm-up on text no fill reads, so no fill finds its rows cached
            at = 0
            for n in sizes:
                if len(base) < at + n:
                    break
                toks, at = base[at : at + n], at + n  # each fill its own stretch of the text
                r = _complete(port, toks)
                t = r.get("timings") or {}
                fill = {
                    "tokens": t.get("prompt_n"),
                    "pp_tps": round(t.get("prompt_per_second") or 0, 1),
                    "tg_tps": round(t.get("predicted_per_second") or 0, 1),
                    "draft": [t.get("draft_n_accepted"), t.get("draft_n")],
                }
                row["fills"].append(fill)
                log(f"fill {fill['tokens']}: prefill {fill['pp_tps']} t/s, decode {fill['tg_tps']} t/s")
            if image and row["vision"]:
                b64 = base64.b64encode(Path(image).read_bytes()).decode()
                r = _http(
                    port,
                    "/v1/chat/completions",
                    {
                        "max_tokens": 2000,
                        "messages": [
                            {
                                "role": "user",
                                "content": [
                                    {
                                        "type": "text",
                                        "text": "What text is written in this image? Answer with the text only.",
                                    },
                                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}},
                                ],
                            }
                        ],
                    },
                )
                row["image"] = (r["choices"][0]["message"].get("content") or "").strip()[:120]
    except Exception as e:
        row["error"] = repr(e)[:300]
    finally:
        proc.terminate()
        try:
            proc.wait(30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
    append(row)
    return row


def _needs_layers(preset):
    from craftwerk.ui_qt.shared import model_overrides as mo

    data = mo.load_base(preset) or {}
    if "{n_cpu_moe}" not in str(data.get("server_command_template", "")):
        raise ValueError(f"{preset!r} has no --n-cpu-moe {{n_cpu_moe}} in its template, so layers cannot vary")


def find_layers(preset, target, overrides=None, fills=FILLS, log=print):
    """The fewest expert layers in RAM whose fitted context reaches target: context probes, then one full measure."""
    _needs_layers(preset)
    base = dict(overrides or {})
    probes = {}

    def ctx(n):
        if n not in probes:
            probes[n] = measure(preset, {**base, "n_cpu_moe": n}, fills=(), log=log)
        return probes[n].get("n_ctx_fit") or 0

    if ctx(MAX_LAYERS) < target:
        log(f"even every expert layer in RAM fits {ctx(MAX_LAYERS)}, below {target}")
        return list(probes.values())
    lo, hi = 0, MAX_LAYERS
    if ctx(0) >= target:
        hi = 0
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if ctx(mid) >= target:
            hi = mid
        else:
            lo = mid
    log(f"{hi} expert layers in RAM fit {ctx(hi)} tokens, target {target}")
    return list(probes.values()) + [measure(preset, {**base, "n_cpu_moe": hi}, fills=fills, log=log)]


def ladder(preset, overrides=None, fills=FILLS, log=print):
    """One full measure per rung of LADDER expert layers in RAM."""
    _needs_layers(preset)
    return [measure(preset, {**dict(overrides or {}), "n_cpu_moe": n}, fills=fills, log=log) for n in LADDER]


def run(preset, mode="measure", target=None, overrides=None, fills=FILLS, image=None, force=False, log=print):
    """One benchmark request; refuses while another llama-server runs unless force."""
    if live_servers() and not force:
        raise RuntimeError("a llama-server is running: stop it first, since a shared GPU fits less")
    if mode == "target":
        if not target:
            raise ValueError("mode target needs --target TOKENS")
        return find_layers(preset, int(target), overrides, fills, log)
    if mode == "ladder":
        return ladder(preset, overrides, fills, log)
    return [measure(preset, overrides, fills, image, log=log)]


EXTRA = (
    ("moe_cache_mib", "expert cache MiB"),
    ("n_ubatch", "ubatch"),
    ("mmproj_offload", "vision encoder on GPU"),
    ("lazy_mode", "lazy mode"),
    ("image_max_tokens", "image tokens max"),
)


def describe(r):
    """One line per row, as the panel, the agent and the terminal read it."""
    s = r.get("settings", {})
    extra = "".join(f" | {label} {s[k]}" for k, label in EXTRA if str(s.get(k, "0")) not in ("0", ""))
    when = _when(r).astimezone().strftime("%Y-%m-%d %H:%M") if r.get("ts") else ""
    head = (
        f"{when} {r.get('preset')} | layers in RAM {s.get('n_cpu_moe', '0')}"
        f" | vision {s.get('vision', '-')}{extra} | build {r.get('build') or '?'}"
    )
    if r.get("error"):
        return head + " | ERROR " + r["error"]
    fills = "; ".join(
        f"{f['tokens']} tok: prefill {f['pp_tps']} t/s, decode {f['tg_tps']} t/s" for f in r.get("fills", [])
    )
    img = f" | image read: {r['image']}" if r.get("image") else ""
    return head + f" | fits {r.get('n_ctx_fit')} tokens" + (" | " + fills if fills else " | context probe") + img


COLUMNS = (
    "preset",
    "experts in RAM",
    "vision",
    "KV",
    "other",
    "max context",
    "8k prompt: prefill / decode",
    "long prompt: prefill / decode",
    "runs",
    "measured",
)
COLUMN_TIPS = (
    "The preset; the full name is in the tooltip.",
    "Expert layers kept in system RAM (--n-cpu-moe).",
    "The vision encoder loaded or not.",
    "The KV cache type, keys/values when they differ.",
    "Further settings that differ from the default.",
    "The context --fit reached on the newest run, in k of 1024 tokens; in brackets the range over "
    "every run, since desktop apps holding VRAM move it.",
    "Tokens per second with an 8000-token prompt: reading the prompt / writing the answer, then the "
    "share of drafted tokens accepted. A * marks a run of the old repeated prompt, which read both "
    "speeds far too high: measure again. Sorts by the answer.",
    "The same with the long prompt, @ naming its size.",
    "Runs behind this row.",
    "The newest run.",
)
LONG = 30000  # a fill of this many tokens or more is the long prompt; below it the ~8k one


def configs(rs):
    """Rows grouped by preset and settings, one entry per combination, newest first. Each carries its runs, the
    newest row with a fitted context, that context and its range over the runs, the newest ~8k and long fill, and
    the newest run's error."""
    groups = {}
    for r in rs:
        groups.setdefault((r.get("preset"), tuple(sorted((r.get("settings") or {}).items()))), []).append(r)
    out = []
    for (preset, _s), runs in groups.items():
        runs = sorted(runs, key=_when)
        ok = [r for r in runs if r.get("n_ctx_fit") and not r.get("error")]
        fits = [r["n_ctx_fit"] for r in ok]
        fill = {}
        for r in reversed(ok):
            for f in reversed(r.get("fills") or []):
                kind = "long" if (f.get("tokens") or 0) >= LONG else "short"
                if f.get("tokens") and kind not in fill:
                    fill[kind] = dict(f, repeated=r.get("prompt") != PROMPT)
        out.append(
            {
                "preset": preset,
                "settings": dict(runs[-1].get("settings") or {}),
                "runs": runs,
                "row": ok[-1] if ok else None,
                "fit": fits[-1] if fits else None,
                "fit_range": (min(fits), max(fits)) if fits else None,
                "short": fill.get("short"),
                "long": fill.get("long"),
                "error": runs[-1].get("error"),
            }
        )
    return sorted(out, key=lambda c: _when(c["runs"][-1]), reverse=True)


def cells(c, exact=False):
    """A combination as text, in COLUMNS order: the panel shows contexts in k, the agent and the terminal exact."""
    s = c["settings"]
    k = (lambda n: str(n)) if exact else (lambda n: f"{n // 1024}k")
    layers = str(s.get("n_cpu_moe", "0"))
    kt, kv = s.get("cache_type_k", "-"), s.get("cache_type_v", "-")
    other = ", ".join(f"{label} {s[key]}" for key, label in EXTRA if str(s.get(key, "0")) not in ("0", ""))
    if c["fit"]:
        lo, hi = c["fit_range"]
        ctx = k(c["fit"]) + (f" ({k(lo)}-{k(hi)})" if hi - lo > 2048 else "")
    else:
        ctx = "error" if c["error"] else "-"
    short, long_ = c["short"], c["long"]
    stamp = "%Y-%m-%d %H:%M" if exact else "%m-%d %H:%M"
    when = _when(c["runs"][-1]).astimezone().strftime(stamp) if c["runs"][-1].get("ts") else "-"
    return [
        c["preset"] or "-",
        "all" if layers.isdigit() and int(layers) >= MAX_LAYERS else layers,
        s.get("vision", "-"),
        kt if kt == kv else f"{kt}/{kv}",
        other or "-",
        ctx,
        _speeds(short),
        _speeds(long_, at=True),
        str(len(c["runs"])),
        when,
    ]


def _speeds(f, at=False):
    """prefill / decode of a fill, the draft acceptance, its size when at, and a * for the old repeated prompt."""
    if not f:
        return "-"
    acc, drafted = (f.get("draft") or [None, None])[:2]
    share = f" {acc / drafted:.0%}" if acc is not None and drafted else ""
    size = f" @{round(f['tokens'] / 1000)}k" if at else ""
    return f"{f['pp_tps']:.0f} / {f['tg_tps']:.1f}{share}{size}" + ("*" if f.get("repeated") else "")


def table_text(cs, exact=True):
    """The combinations as a markdown table, as the agent and the terminal read them, with the llama.cpp build of
    each row's newest run, which the panel shows in its tooltip instead."""
    cols = COLUMNS + ("build",)
    lines = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    lines += ["| " + " | ".join(cells(c, exact) + [str(c["runs"][-1].get("build") or "?")]) + " |" for c in cs]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m craftwerk.bench", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("machine")
    sh = sub.add_parser("show")
    sh.add_argument("--preset")
    rn = sub.add_parser("run")
    rn.add_argument("--preset", required=True)
    rn.add_argument("--mode", choices=("measure", "target", "ladder"), default="measure")
    rn.add_argument("--target", type=int)
    rn.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    rn.add_argument("--fills", default=",".join(str(f) for f in FILLS))
    rn.add_argument("--image")
    rn.add_argument("--force", action="store_true")
    rn.add_argument("--json", action="store_true", help="print the rows as one JSON line last")
    a = ap.parse_args(argv)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # a cancel ends the run through finally: no server left
    if a.cmd == "machine":
        print(json.dumps(machine()))
        return 0
    if a.cmd == "show":
        cs = configs(rows(a.preset))
        print(table_text(cs) if cs else "no measurements on this machine yet")
        return 0
    over = dict(kv.split("=", 1) for kv in a.set)
    fills = tuple(int(x) for x in a.fills.split(",") if x.strip())
    try:
        out = run(a.preset, a.mode, a.target, over, fills, a.image, a.force, log=lambda m: print(m, flush=True))
    except (RuntimeError, ValueError) as e:
        print("REFUSED: " + str(e), flush=True)
        if a.json:
            print(json.dumps({"error": str(e), "rows": []}))
        return 2
    for r in out:
        print(describe(r), flush=True)
    if a.json:
        print(json.dumps({"error": None, "rows": out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
