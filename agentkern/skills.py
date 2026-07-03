"""
Skill system for the Dev-Center Agent.

A skill is a markdown file with YAML-ish frontmatter:

    ---
    name: my-skill
    description: When to use this skill, in one or two sentences.
    requires_confirmation: false
    write_authority: read | write | shell
    ---
    # My Skill
    Body text the agent reads on demand.

Skills live in two folders:
  - craftwerk/core/skills/      — defaults shipped with the Dev Center
  - <project>/.craftwerk/skills/ — project-local skills

Project-local skills override defaults of the same name. Each skill's
description is injected into the system prompt; the body is loaded on
demand by the agent via read_file.
"""

from __future__ import annotations
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional


@dataclass
class Skill:
    name: str
    description: str
    path: Path                          # absolute path on disk
    relative_path: str                  # path used by the agent (relative to project or app root)
    source: str                         # "default" or "project"
    requires_confirmation: bool = False
    write_authority: str = "read"       # "read" | "write" | "shell"
    thinking: str = "on"                # patch387: "on" | "off" (per-request enable_thinking)
    raw_frontmatter: dict = field(default_factory=dict)
    has_references: bool = False    # sibling references/ dir present
    has_scripts: bool = False       # sibling scripts/ dir (project-local runnable)
    script_paths: list = field(default_factory=list)  # project-local runnable script paths (patch210)
    warnings: list = field(default_factory=list)  # soft-validation findings (panel surfaces)
    enabled: bool = True            # patch459: discovery-level overlay (agent.json disabled_skills)


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    """Parse the YAML-ish frontmatter at the top of a skill file.

    Accepts a simple key: value format — no nesting, no lists. This keeps
    skills authorable by hand without a YAML dependency. Returns
    ({} , full_text) if no frontmatter is present.
    """
    if not text.startswith("---"):
        return {}, text
    # Find the closing --- on its own line
    lines = text.splitlines(keepends=True)
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text

    meta = {}
    for raw in lines[1:end_idx]:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        key = key.strip()
        val = val.strip()
        # Strip surrounding quotes if present
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        # Coerce common booleans
        if val.lower() in ("true", "yes"):
            meta[key] = True
        elif val.lower() in ("false", "no"):
            meta[key] = False
        else:
            meta[key] = val

    body = "".join(lines[end_idx + 1:])
    return meta, body


def _load_skill_file(skill_file: Path, source: str, base_for_relpath: Path) -> Skill | None:
    """Read one skill file and return a Skill object, or None if invalid."""
    try:
        text = skill_file.read_text(encoding="utf-8")
    except Exception as e:
        logging.warning("Skill load failed (%s): %s", skill_file, e)
        return None

    meta, _body = _parse_frontmatter(text)
    name = meta.get("name") or skill_file.parent.name
    description = meta.get("description", "").strip()
    if not description:
        logging.warning("Skill %s has no description — skipped.", skill_file)
        return None

    write_auth = str(meta.get("write_authority", "read")).lower()
    if write_auth not in ("read", "write", "shell"):
        logging.warning("Skill %s: invalid write_authority %r, defaulting to 'read'",
                        skill_file, write_auth)
        write_auth = "read"

    # [onboard-skills-abs-v1]
    # Default skills live inside the app, not the project. Emit the
    # absolute path so the agent's read_file call resolves cleanly
    # against the read-only exemption in file_tools._jail. Project
    # skills keep their project-relative path.
    if source == "default":
        relative_path = str(skill_file.resolve())
    else:
        try:
            rel = skill_file.relative_to(base_for_relpath)
            relative_path = str(rel).replace("\\", "/")
        except ValueError:
            relative_path = str(skill_file.resolve())

    # patch210: hard-fail non-kebab name (breaks folder-name + prompt anchor).
    _name_for_check = meta.get("name") or skill_file.parent.name
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", _name_for_check or ""):
        logging.warning("Skill %s: name %r not kebab-case — skipped.",
                        skill_file, _name_for_check)
        return None
    # patch199a: soft validation. NEVER skips — collects findings the Workshop
    # skill panel surfaces with an inspect/repair action. Hard fails (no
    # description, unreadable) already returned None above.
    _warn = []
    _known = {"name", "description", "requires_confirmation", "write_authority", "thinking", "authored_by"}
    for _k in meta.keys():
        if _k not in _known:
            _warn.append(f"unknown frontmatter key: {_k!r}")
    if "<" in description or ">" in description:
        _warn.append("description contains angle brackets (breaks prompt rendering)")
    if len(description) > 1024:
        _warn.append(f"description too long ({len(description)} chars, max 1024)")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", name or ""):
        _warn.append(f"name {name!r} is not kebab-case")
    for _m in _warn:
        logging.warning("Skill %s: %s", skill_file, _m)
    # patch210: project-local scripts/ → relative paths for the use_skill body.
    _script_paths = []
    _scripts_dir = skill_file.parent / "scripts"
    if source == "project" and _scripts_dir.is_dir():
        for _sp in sorted(_scripts_dir.glob("*")):
            if _sp.is_file():
                try:
                    _script_paths.append(str(_sp.relative_to(base_for_relpath)).replace("\\", "/"))
                except ValueError:
                    _script_paths.append(str(_sp.resolve()))
    return Skill(
        name=name,
        description=description,
        path=skill_file,
        relative_path=relative_path,
        source=source,
        requires_confirmation=bool(meta.get("requires_confirmation", False)),
        write_authority=write_auth,
        thinking=str(meta.get("thinking", "on")).lower(),
        raw_frontmatter=meta,
        has_references=(skill_file.parent / "references").is_dir(),
        has_scripts=(source == "project" and (skill_file.parent / "scripts").is_dir()),
        script_paths=_script_paths,
        warnings=_warn,
    )


# --- patch451 (G2-6): HUMAN-ONLY install of an agent-drafted skill ---
def install_pending_skill(project_root, name: str) -> Path:
    """Move .craftwerk/pending_skills/<name>/ -> .craftwerk/skills/<name>/.
    Human-invoked only (bridge/CLI); marks the pending_tasks row done (best-effort)."""
    import shutil as _sh
    root = Path(project_root)
    from agentkern.config import dc_dir as _dc665
    src = _dc665(root) / "pending_skills" / name
    if not (src / "SKILL.md").exists():
        raise FileNotFoundError(f"no pending skill '{name}'")
    dst = _dc665(root) / "skills" / name
    if dst.exists():
        raise FileExistsError(f"skill '{name}' already installed")
    dst.parent.mkdir(parents=True, exist_ok=True)
    _sh.move(str(src), str(dst))
    # patch459: provenance stamp - this path IS the agent-authored install.
    try:
        _sf = dst / "SKILL.md"
        _txt = _sf.read_text(encoding="utf-8")
        if "authored_by:" not in _txt:
            if _txt.startswith("---"):
                _txt = _txt.replace("---", "---\nauthored_by: agent", 1)
            else:
                _txt = "---\nauthored_by: agent\n---\n" + _txt
            _sf.write_text(_txt, encoding="utf-8")
    except Exception as e:
        print(f"install_pending_skill: authored_by stamp failed: {e}")
    try:
        from agentkern import store_db as _db
        conn = _db.connect()
        try:
            row = conn.execute(
                "SELECT event_id FROM pending_tasks WHERE kind='skill_install' "
                "AND status='pending' AND payload_json LIKE ?",
                ('%\"name\": \"' + name + '\"%',)).fetchone()
            if row:
                _db.set_pending_task_status(conn, row[0], "done")
                conn.commit()
        finally:
            conn.close()
    except Exception as e:   # file move IS the install; bookkeeping best-effort
        print(f"install_pending_skill: task bookkeeping failed: {e}")
    return dst


# --- patch459: discovery-level enable/disable overlay + human-only delete ---
def _agent_json(project_root) -> Path:
    from agentkern.config import dc_dir as _dc665
    return _dc665(project_root) / "agent.json"

def load_disabled_skills(project_root) -> set:
    import json
    try:
        return set(json.loads(_agent_json(project_root).read_text()).get("disabled_skills", []))
    except Exception:
        return set()

def set_skill_enabled(project_root, name: str, enabled: bool) -> None:
    """HUMAN-ONLY (UI). Overlay in agent.json disabled_skills; folder untouched."""
    import json
    p = _agent_json(project_root)
    try:
        cfg = json.loads(p.read_text()) if p.exists() else {}
    except Exception:
        cfg = {}
    d = set(cfg.get("disabled_skills", []))
    (d.discard if enabled else d.add)(name)
    cfg["disabled_skills"] = sorted(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cfg, indent=2))

def delete_skill(project_root, name: str) -> None:
    """HUMAN-ONLY. Project skills only; system (shipped) skills are locked."""
    import shutil as _sh
    from agentkern.config import dc_dir as _dc665
    d = _dc665(project_root) / "skills" / name
    if not (d / "SKILL.md").exists():
        raise FileNotFoundError(f"no project skill '{name}' (system skills are locked)")
    _sh.rmtree(d)
    set_skill_enabled(project_root, name, True)  # drop stale disabled entry


def discover_skills(project_root: Path | None, app_root: Path | None = None,
                    include_disabled: bool = False) -> list[Skill]:
    """Return the merged skill catalog for the current session.

    Project-local skills (`<project>/.craftwerk/skills/*.md`) override
    defaults (`<app>/craftwerk/core/skills/*.md`) of the same name.

    `app_root` defaults to the craftwerk package directory; passing it
    explicitly is useful in tests.
    """
    catalog: dict[str, Skill] = {}

    # 1. Defaults
    if app_root is None:
        # patch602: post-H1 home - agentkern/skills.py -> sibling skills/ dir
        app_root = Path(__file__).resolve().parent
    default_dir = app_root / "skills"
    if default_dir.is_dir():
        for f in sorted(default_dir.glob("*/SKILL.md")):
            skill = _load_skill_file(f, source="default", base_for_relpath=app_root)
            if skill:
                catalog[skill.name] = skill

    # 2. Project-local (overrides defaults by name)
    if project_root is not None:
        from agentkern.config import dc_dir as _dc665
        project_dir = _dc665(project_root) / "skills"
        if project_dir.is_dir():
            for f in sorted(project_dir.glob("*/SKILL.md")):
                skill = _load_skill_file(f, source="project",
                                          base_for_relpath=project_root)
                if skill:
                    catalog[skill.name] = skill

    disabled = load_disabled_skills(project_root) if project_root else set()
    out = []
    for s in sorted(catalog.values(), key=lambda s: s.name):
        s.enabled = s.name not in disabled
        if s.enabled or include_disabled:
            out.append(s)
    return out


def format_skills_for_prompt(skills: list[Skill]) -> str:
    """Render the catalog as a system-prompt section. Description-only —
    bodies are loaded on demand by the agent via read_file."""
    if not skills:
        return ""
    lines = ["## Available skills",
             "",
             "Skills are reusable procedural recipes. Read a skill's body via "
             "`read_file` before acting on it. Project-local skills override "
             "defaults of the same name.",
             ""]
    for s in skills:
        flags = []
        if s.write_authority != "read":
            flags.append(f"write_authority={s.write_authority}")
        if s.requires_confirmation:
            flags.append("requires_confirmation")
        suffix = f"  [{', '.join(flags)}]" if flags else ""
        lines.append(f"- **{s.name}** ({s.source}, `{s.relative_path}`){suffix}")
        lines.append(f"  {s.description}")
    return "\n".join(lines)
