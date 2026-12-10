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
MAX_LAYERS = 64            # past every MoE model's layer count: n_cpu_moe at this value keeps all experts in RAM
SETTING_KEYS = ("n_cpu_moe", "moe_cache_mib", "cache_type_k", "cache_type_v", "vision", "spec_type", "n_ubatch")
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
    gpu = [l for l in _out(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
           .splitlines() if "," in l]
    name, vram = [x.strip() for x in gpu[0].split(",", 1)] if gpu else ("no GPU", "0")
    info = Path("/proc/meminfo").read_text() if Path("/proc/meminfo").exists() else ""
    kb = re.search(r"MemTotal:\s+(\d+)", info)
    cpuinfo = Path("/proc/cpuinfo").read_text() if Path("/proc/cpuinfo").exists() else ""
    cpu = re.search(r"model name\s*:\s*(.+)", cpuinfo)
    ram = round(int(kb.group(1)) / 1024 / 1024) if kb else 0
    vram_gb = round(int(vram) / 1024) if vram.isdigit() else 0
    return {"id": f"{name} {vram_gb}GB, {ram}GB RAM", "gpu": name, "vram_gb": vram_gb, "ram_gb": ram,
            "cpu": cpu.group(1).strip() if cpu else ""}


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
    return {k: str(params[k]) for k in SETTING_KEYS if params.get(k) is not None}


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
    req = urllib.request.Request(url, json.dumps(body).encode() if body is not None else None,
                                 {"Content-Type": "application/json"})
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


FILLER = Path(__file__).parent / "ui_qt" / "agent_controller.py"
ASK = "\n\nSummarize the code above in three sentences."


def _filler(port):
    """One source file of craftwerk tokenized by the server under test: the text every row of the store prefilled."""
    return _http(port, "/tokenize", {"content": FILLER.read_text(encoding="utf-8", errors="replace")})["tokens"]


def _complete(port, toks):
    prompt = _http(port, "/detokenize", {"tokens": toks})["content"] + ASK
    return _http(port, "/completion", {"prompt": prompt, "n_predict": 256, "temperature": 0.6, "cache_prompt": False})


def measure(preset, overrides=None, fills=FILLS, image=None, port=PORT, log=print):
    """Start the preset's server with --fit, read the context it chose, prefill each fill and decode 256 tokens."""
    argv, work_dir, params = build_command(preset, overrides, port)
    m = machine()
    row = {"ts": datetime.now().astimezone().isoformat(timespec="seconds"), "machine": m["id"],
           "build": build_of(argv, work_dir), "preset": preset, "settings": settings_of(params),
           "n_ctx_fit": None, "vision": None, "vram_mib": None, "fills": [], "image": None, "error": None}
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            row["error"] = f"port {port} is in use"
            append(row)
            return row
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    logf = BENCH_DIR / "last-server.log"
    log(f"start {preset} {json.dumps(row['settings'])}")
    proc = subprocess.Popen(argv + ["--log-file", str(logf)], cwd=work_dir, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    try:
        if not _wait(proc, port):
            tail = logf.read_text(errors="replace").splitlines()[-3:] if logf.exists() else []
            row["error"] = "the server did not start: " + " | ".join(t.strip()[:160] for t in tail)
        else:
            props = _http(port, "/props")
            row["n_ctx_fit"] = (props.get("default_generation_settings") or {}).get("n_ctx")
            row["vision"] = bool((props.get("modalities") or {}).get("vision"))
            row["vram_mib"] = (_out(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"])
                               .strip().splitlines() or [None])[0]
            log(f"fits {row['n_ctx_fit']} tokens")
            base = _filler(port) if fills else []
            if base:
                _complete(port, base[:2000])  # warm-up: a cold first prefill read 589 t/s where the next read 1547
            for want in fills:
                n = min(int(want), (row["n_ctx_fit"] or 0) - 600)
                if n < 1000 or not base:
                    continue
                toks = (base * (n // len(base) + 1))[:n]
                r = _complete(port, toks)
                t = r.get("timings") or {}
                fill = {"tokens": t.get("prompt_n"), "pp_tps": round(t.get("prompt_per_second") or 0, 1),
                        "tg_tps": round(t.get("predicted_per_second") or 0, 1),
                        "draft": [t.get("draft_n_accepted"), t.get("draft_n")]}
                row["fills"].append(fill)
                log(f"fill {fill['tokens']}: prefill {fill['pp_tps']} t/s, decode {fill['tg_tps']} t/s")
            if image and row["vision"]:
                b64 = base64.b64encode(Path(image).read_bytes()).decode()
                r = _http(port, "/v1/chat/completions", {"max_tokens": 2000, "messages": [{"role": "user", "content": [
                    {"type": "text", "text": "What text is written in this image? Answer with the text only."},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64," + b64}}]}]})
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


EXTRA = (("moe_cache_mib", "expert cache MiB"), ("n_ubatch", "ubatch"), ("mmproj_offload", "vision encoder on GPU"))


def describe(r):
    """One line per row, as the panel, the agent and the terminal read it."""
    s = r.get("settings", {})
    extra = "".join(f" | {label} {s[k]}" for k, label in EXTRA if str(s.get(k, "0")) not in ("0", ""))
    when = _when(r).astimezone().strftime("%Y-%m-%d %H:%M") if r.get("ts") else ""
    head = (f"{when} {r.get('preset')} | layers in RAM {s.get('n_cpu_moe', '0')}"
            f" | vision {s.get('vision', '-')}{extra} | build {r.get('build') or '?'}")
    if r.get("error"):
        return head + " | ERROR " + r["error"]
    fills = "; ".join(f"{f['tokens']} tok: prefill {f['pp_tps']} t/s, decode {f['tg_tps']} t/s"
                      for f in r.get("fills", []))
    img = f" | image read: {r['image']}" if r.get("image") else ""
    return head + f" | fits {r.get('n_ctx_fit')} tokens" + (" | " + fills if fills else " | context probe") + img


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
        rs = rows(a.preset)
        print("\n".join(describe(r) for r in rs) if rs else "no measurements on this machine yet")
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
