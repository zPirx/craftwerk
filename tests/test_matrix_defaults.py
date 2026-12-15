"""The autonomy the matrix shows for an unset row is the one the engine applies."""

import ast
from pathlib import Path

from agentkern.curation import DEFAULTS

SETTINGS = Path(__file__).resolve().parents[1] / "src" / "craftwerk" / "ui_qt" / "components" / "settings" / "agent.py"


def test_shown_defaults_are_the_engine_defaults():
    tree = ast.parse(SETTINGS.read_text())
    shown = [
        ast.literal_eval(n.value)
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "_DEF_AUT"
    ]
    assert len(shown) == 1
    assert shown[0] == {k: DEFAULTS[k] for k in shown[0]}
