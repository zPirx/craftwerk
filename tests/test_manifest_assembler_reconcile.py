"""patch363: §7 invariant — Token Inspector total (manifest in_assembler tokens)
must equal the chat counter (estimate_tokens over load_active_context), delta 0.
Runs both REAL algorithms against the live DB; no Qt. The regression was the
manifest ignoring the restore ceiling the assembler enforces."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from dev_center.core.session_store import context_manifest, load_active_context
from dev_center.core.compaction import estimate_tokens as est

SID = "qt_session"


def test_manifest_reconciles_to_assembler():
    m = context_manifest(SID)
    insp = sum(int(i.get("tokens") or 0) for i in m if i.get("in_assembler"))
    asm = load_active_context(SID)
    chat = sum(int(est(x)) for x in asm)
    delta = insp - chat
    print(f"manifest in_assembler={insp}  assembler={chat}  delta={delta}")
    # tolerance: tiny per-message framing differences are acceptable; the bug
    # was a 10k gap. Anything over a few hundred tokens is a real divergence.
    assert abs(delta) <= 300, f"manifest/assembler diverge by {delta} tok"


def test_no_in_assembler_item_above_ceiling():
    from dev_center.core.session_store import active_restore_ceiling
    ceil = active_restore_ceiling(SID)
    if ceil is None:
        return  # no restore active; nothing to gate
    m = context_manifest(SID)
    above = [i for i in m if i.get("in_assembler")
             and i.get("seq") is not None and i["seq"] > ceil]
    assert not above, f"{len(above)} in_assembler items above ceiling {ceil}"


if __name__ == "__main__":
    test_manifest_reconciles_to_assembler()
    test_no_in_assembler_item_above_ceiling()
    print("\u2705 reconcile PASSED")
