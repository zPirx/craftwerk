import importlib.util
from pathlib import Path
import logging

def load_project_hooks(project_root: Path, registry):
    """Load .craftwerk/hooks/*.py files."""
    # Accommodate both old tree and new tree layouts during migration
    from agentkern.config import dc_dir as _dc665
    hooks_dir = _dc665(project_root) / "hooks"
    if not hooks_dir.exists():
        hooks_dir = project_root / "craftwerk" / "user" / "hooks"

    if not hooks_dir.exists():
        return

    for py_file in hooks_dir.glob("*.py"):
        spec = importlib.util.spec_from_file_location(py_file.stem, py_file)
        module = importlib.util.module_from_spec(spec)
        try:
            spec.loader.exec_module(module)
            if hasattr(module, "register"):
                module.register(registry)
        except Exception as e:
            logging.warning(f"Failed to load hook {py_file}: {e}")
