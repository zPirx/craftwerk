"""1041: model preset overrides - tmp/<name>.override.yaml layered over base YAML.
One merge algorithm, two callers (settings preview + processes launch)."""
import re
from pathlib import Path
import yaml

MODELS_DIR = Path.home() / ".config/craftwerk/models"
TMP_DIR = MODELS_DIR / "tmp"

# what a launch parameter's label says on hover, where its llama.cpp name alone does not
PARAM_TIPS = {
    "vision": "Load the image encoder (--mmproj), so the agent reads images.",
    "mmproj_offload": "The vision encoder on the GPU: an image reads in about a second instead of half a minute "
                      "on the CPU, but its weights take VRAM the context would use.",
    "image_max_tokens": "The most tokens one image may take (--image-max-tokens); 0 keeps the model's own cap. "
                        "Fewer tokens read an image faster, with less detail.",
    "lazy_mode": "off keeps a CPU tensor over 4 GiB, such as a per-layer embedding, in RAM; auto reads its rows "
                 "from disk per token.",
}

# group, key, widget, (min, max, step) or choices
PARAM_SPECS = [
    ("Model and Runtime", "n_ctx",        "slider", (4096, 1048576, 1024)),
    ("Model and Runtime", "n_gpu_layers", "slider", (0, 99, 1)),
    ("Model and Runtime", "n_parallel",   "spin",   (1, 8, 1)),
    ("Model and Runtime", "fit",          "flag",   None),
    ("Model and Runtime", "flash_attn",   "flag",   None),
    ("Model and Runtime", "vision",       "flag",   None),  # off drops --mmproj: one preset serves both
    ("Model and Runtime", "mmproj_offload", "flag", None),  # the vision encoder on the GPU: fast images, less context
    ("Model and Runtime", "image_max_tokens", "spin", (0, 4096, 256)),  # 0: the model's own cap
    ("Model and Runtime", "n_cpu_moe",    "spin",   (0, 99, 1)),  # MoE expert layers kept in RAM: more context, slower
    ("Model and Runtime", "moe_cache_mib", "slider", (0, 16384, 512)),  # GPU cache for the experts in RAM
    # llama.cpp --lazy-mode: auto reads the rows of a CPU tensor over 4 GiB (a per-layer embedding) from disk per
    # token; off keeps it in RAM - on a slow disk auto read 834 t/s of prefill where off read 6275
    ("Model and Runtime", "lazy_mode",    "combo",  ["auto", "on", "off"]),
    ("Sampling", "temp",             "dspin", (0.0, 2.0, 0.05)),
    ("Sampling", "top_p",            "dspin", (0.0, 1.0, 0.01)),
    ("Sampling", "min_p",            "dspin", (0.0, 1.0, 0.01)),
    ("Sampling", "top_k",            "spin",  (0, 200, 1)),
    ("Sampling", "presence_penalty", "dspin", (0.0, 2.0, 0.05)),
    ("Sampling", "repeat_penalty",   "dspin", (0.0, 2.0, 0.05)),
    ("Threads and Network", "threads",       "spin", (1, 64, 1)),
    ("Threads and Network", "threads_batch", "spin", (1, 64, 1)),
    ("Threads and Network", "threads_http",  "spin", (1, 32, 1)),
    ("Threads and Network", "port",          "spin", (1024, 65535, 1)),
    ("Cache and Speculative", "cache_type_k",     "combo", ["f16", "q8_0", "q4_0"]),
    ("Cache and Speculative", "cache_type_v",     "combo", ["f16", "q8_0", "q4_0"]),
    ("Cache and Speculative", "cache_ram",        "slider", (0, 65536, 1024)),
    ("Cache and Speculative", "spec_type",        "combo", ["none", "draft", "draft-mtp"]),
    ("Cache and Speculative", "spec_draft_n_max", "spin", (0, 16, 1)),
    ("Reasoning", "reasoning",        "flag",  None),
    ("Reasoning", "reasoning_format", "combo", ["auto", "deepseek", "none"]),
]

def _base_path(name):  return MODELS_DIR / f"{name}.yaml"
def _ovr_path(name):
    TMP_DIR.mkdir(parents=True, exist_ok=True)
    return TMP_DIR / f"{name}.override.yaml"

def load_base(name):
    p = _base_path(name)
    if not p.exists(): return None
    return yaml.safe_load(p.read_text()) or {}

def base_defaults(data):
    out = {}
    for k, v in (data.get("server_parameters") or {}).items():
        out[k] = v.get("default") if isinstance(v, dict) else v
    tpl = str(data.get("server_command_template") or "")
    if "vision" not in out and "--mmproj" in tpl:
        out["vision"] = "on"  # a preset loading an image encoder has the switch without declaring it
    if "mmproj_offload" not in out and "--mmproj" in tpl:  # where its template puts the encoder; llama.cpp: GPU
        out["mmproj_offload"] = "off" if "--no-mmproj-offload" in tpl else "on"
    if "image_max_tokens" not in out and "--mmproj" in tpl:
        out["image_max_tokens"] = 0
    return out

def load_override(name):
    p = _ovr_path(name)
    if not p.exists(): return {}
    try: return yaml.safe_load(p.read_text()) or {}
    except Exception: return {}

def has_override(name): return _ovr_path(name).exists()

def merged_params(name, data=None):
    """base defaults with override values layered on top -> flat {key: value}."""
    data = data or load_base(name) or {}
    vals = base_defaults(data)
    vals.update(load_override(name))
    return vals

def save_override(name, values):
    """persist only keys that DIFFER from base; equal-to-base -> clear + return False."""
    base = base_defaults(load_base(name) or {})
    diff = {k: v for k, v in values.items()
            if k in base and str(v) != str(base[k])}
    fo = values.get("flags_off")
    if fo: diff["flags_off"] = sorted(fo)  # 1045: no base counterpart, kept verbatim
    p = _ovr_path(name)
    if not diff:
        if p.exists(): p.unlink()
        return False
    p.write_text(yaml.safe_dump(diff))
    return True

def clear_override(name):
    p = _ovr_path(name)
    if p.exists(): p.unlink()

def delete_preset(name):
    clear_override(name)
    b = _base_path(name)
    if b.exists(): b.unlink()

def vision_off(params):
    """Is the vision switch of these parameters off? A preset without the switch keeps its --mmproj."""
    return str(params.get("vision", "on")).strip().lower() in ("off", "false", "0", "no")


def render_command(name, data=None, params=None):
    """The llama-server command of a preset: its template filled from the merged parameters (params when given),
    with the flags_off override and the vision switch applied. The one renderer for preview, launch and benchmark."""
    data = data or load_base(name)
    if data is None: return "Model YAML not found."
    params = merged_params(name, data) if params is None else params
    cmd = data.get("server_command_template", "No template found.")
    for k, v in params.items():
        cmd = cmd.replace("{%s}" % k, str(v))
    for k, v in data.items():
        if isinstance(v, (str, int, float)):
            cmd = cmd.replace("{%s}" % k, str(v))
    # 1045: flags_off - literal bare flags removed from the rendered command
    for f in (load_override(name).get("flags_off") or []):
        cmd = cmd.replace(" " + f, "")
    if vision_off(params):
        cmd = re.sub(r"\s--(?:no-)?mmproj-offload\b", "", re.sub(r"\s--mmproj\s+\S+", "", cmd))
    elif params.get("mmproj_offload") is not None and "--mmproj" in cmd:
        cmd = re.sub(r"\s--(?:no-)?mmproj-offload\b", "", cmd)
        if str(params["mmproj_offload"]).strip().lower() in ("off", "false", "0", "no"):
            cmd = re.sub(r"(--mmproj\s+\S+)", r"\1 --no-mmproj-offload", cmd, count=1)
    cap = str(params.get("image_max_tokens") or "0").strip()
    if not vision_off(params) and "--mmproj" in cmd and cap not in ("0", "") and "--image-max-tokens" not in cmd:
        cmd += " --image-max-tokens " + str(int(float(cap)))
    return " ".join(cmd.split())
