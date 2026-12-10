"""Project list persistence and .craftwerk scaffolding.

Extracted from shared.py in patch 13a.
"""

import json
from datetime import datetime
from pathlib import Path

from agentkern.config import INSTRUCTIONS_FILENAME, project_data_dir as engine_dir_of

GLOBAL_CONFIG_DIR = Path.home() / ".config" / "craftwerk"
PROJECTS_FILE = GLOBAL_CONFIG_DIR / "projects.json"

GLOBAL_CONFIG_DIR = Path.home() / ".config" / "craftwerk"
PROJECTS_FILE = GLOBAL_CONFIG_DIR / "projects.json"

SCAFFOLD_INSTRUCTIONS_TEMPLATE = """# {project_name} — Project Map

This file is the project-local complement to `core.md`. It covers what's
specific to this project: layout, terminology, conventions, and active
focus. For agent capabilities and operating rules, see `core.md`. For
deep reference, see `.agentkern/reference/`.

---

## Layout

_Fill in the top-level structure of this project. Example:_

| Area | Path | Notes |
|------|------|-------|
| Backend | `src/api/` | FastAPI routes |
| Frontend | `frontend/` | React + Vite SPA |
| Tests | `tests/` | pytest |

---

## Knowledge base index

Deep documentation lives in `.agentkern/reference/`. Add a `README_*.md`
per major subsystem and list it here so the agent finds it before
scanning the filesystem.

| Topic | File |
|-------|------|
| _(none yet)_ | _add `README_<topic>.md` files in `.agentkern/reference/`_ |

---

## Terminology

_List any project-specific words the agent should disambiguate. Especially
words that collide with Craftwerk concepts. Example:_

- _**preset** — in this project, a YAML run config in `configs/`. Not the
  same as a Craftwerk **context preset** (file selection)._

---

## Project conventions

_List the small rules that shape day-to-day work in this codebase.
Examples:_

- _New endpoints go in `src/api/routes/`. Register them in `main.py`._
- _All new modules need a unit test in `tests/`._
- _Database migrations live in `migrations/` — never edit applied ones._

---

## Current focus

_Fill in whatever you're actively working on. The agent reads this on
every turn._

- _(write your current focus here)_
"""


def _read_projects():
    """Every saved entry, its folder present or not; a file that fails to parse is moved aside, never overwritten."""
    if not PROJECTS_FILE.exists(): return []
    try:
        data = json.loads(PROJECTS_FILE.read_text())
        if data and isinstance(data[0], str):
            return [{"name": Path(p).name, "path": p, "last_opened": datetime.now().isoformat()} for p in data]
        if not isinstance(data, list) or not all(isinstance(p, dict) and "path" in p for p in data):
            raise ValueError("not a list of entries with a path")
        return data
    except (OSError, ValueError, TypeError, KeyError, IndexError) as e:
        aside = PROJECTS_FILE.with_name(PROJECTS_FILE.name + ".corrupt-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
        try:
            PROJECTS_FILE.replace(aside)
            where = "moved aside to " + str(aside)
        except OSError as e2:
            where = "left in place: " + str(e2)
        from craftwerk.ui_qt.shared import global_logs
        global_logs.append("System Log", f"[PROJECTS] {PROJECTS_FILE} could not be read ({e}); {where}")
        return []


def load_projects():
    """The saved projects whose folder exists now - the list the picker shows; the saves keep the rest."""
    return [p for p in _read_projects() if Path(p["path"]).exists()]


def save_project(name, path_str):
    GLOBAL_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    projects = _read_projects()
    _old = next((p for p in projects if p["path"] == path_str), None)  # patch604
    projects = [p for p in projects if p["path"] != path_str]
    _entry = {"name": name, "path": path_str, "last_opened": datetime.now().isoformat()}
    if _old and _old.get("flag"): _entry["flag"] = _old["flag"]
    projects.insert(0, _entry)
    PROJECTS_FILE.write_text(json.dumps(projects[:20], indent=2))


def set_project_flag(path_str, flag):  # patch604: '' clears
    projects = _read_projects()
    for p in projects:
        if p["path"] == path_str:
            if flag: p["flag"] = flag
            else: p.pop("flag", None)
    PROJECTS_FILE.write_text(json.dumps(projects, indent=2))


def remove_project_from_list(path_str):
    projects = [p for p in _read_projects() if p["path"] != path_str]
    PROJECTS_FILE.write_text(json.dumps(projects, indent=2))


# The folders under .craftwerk a new project gets; the chat store lives in the engine, under .agentkern.
HOST_SCAFFOLD_FOLDERS = ("context", "scripts", "logs")


def scaffold_craftwerk(project_path: Path, agent_name: str = "Agent"):
    """Create the .craftwerk/ and .agentkern/ trees for a new project. Includes an empty
    services.json template — users edit it to register backend/frontend/
    other long-running services for this project. The status LEDs row at
    the top of the window auto-populates from this file."""
    import json
    dc_dir = project_path / ".craftwerk"
    engine_dir = engine_dir_of(project_path)
    for folder in HOST_SCAFFOLD_FOLDERS:
        (dc_dir / folder).mkdir(parents=True, exist_ok=True)
    for folder in ["reference", "skills", "hooks"]:
        (engine_dir / folder).mkdir(parents=True, exist_ok=True)

    # agent_instructions.md — short project map, not a behavior manual.
    # Universal operating rules now live in craftwerk/core/prompts/core.md.
    inst_file = engine_dir / INSTRUCTIONS_FILENAME
    if not inst_file.exists():
        inst_file.write_text(
            SCAFFOLD_INSTRUCTIONS_TEMPLATE.format(
                project_name=project_path.name),
            encoding="utf-8"
        )

    # Knowledge base index. Empty by default; users (or the bootstrap
    # workflow) append rows as README_*.md / RESEARCH_*.md files appear.
    kb_index = engine_dir / "reference" / "FILE_REGISTER.md"
    if not kb_index.exists():
        kb_index.write_text(
            "# Knowledge Base Index\n\n"
            "Tracks `README_*.md` and `RESEARCH_*.md` files in this folder.\n"
            "Append rows as docs are added.\n\n"
            "| File | Topic | Type |\n"
            "|------|-------|------|\n",
            encoding="utf-8"
        )

    # services.json — long-running services for the status LED row.
    svc_file = dc_dir / "services.json"
    if not svc_file.exists():
        template = {
            "_comment": (
                "Long-running services for this project. The status LED "
                "row in the main window will poll each service's "
                "health_url and show its state. The command/cwd/env "
                "fields are reserved for future start/stop integration."
            ),
            "services": [
                # Example service entry (commented-out via name=""):
                # {
                #     "name": "backend",
                #     "command": "python -m uvicorn app:app --port 8000",
                #     "cwd": "{project_root}",
                #     "env": {},
                #     "health_url": "http://127.0.0.1:8000/",
                #     "depends_on": []
                # }
            ]
        }
        svc_file.write_text(json.dumps(template, indent=2), encoding="utf-8")

    # patch156: per-project agent identity. Name captured at creation by the
    # project picker; read by config.resolve_agent_name at prompt-assembly time.
    agent_file = engine_dir / "agent.json"
    if not agent_file.exists():
        _nm = (agent_name or "Agent").strip() or "Agent"
        agent_file.write_text(
            json.dumps({"agent_name": _nm}, indent=2), encoding="utf-8")
