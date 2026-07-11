"""Read-only reconcile dossier (K1 rung 1): the deterministic BRIEF, never the decider.

memory.md s4.3 - the supersession check over distillates. On disk the source range
is the `sources=` eid-set in documents.path (NOT a seq column; findings.source_*_seq
are NULL). Identical eid-set = redistill (FACT: later seq supersedes). Overlapping-
but-not-equal = JUDGMENT (consult the agent). Touches NOTHING - returns a dossier.
"""
from urllib.parse import urlparse, parse_qs

from agentkern.store_db import connect


def _sources_of(path):
    # documents.path shape: 'distillate?sources=<eid>[,...]' (new writes);
    # legacy rows persist 'kb/distillate?sources=' - urlparse handles both (1099).
    if not path or "sources=" not in path:
        return frozenset()
    q = parse_qs(urlparse(path).query)
    raw = q.get("sources", [])
    eids = []
    for chunk in raw:
        eids.extend(e for e in chunk.split(",") if e)
    return frozenset(eids)


def _title_of(body):
    # DISTILL_PROMPT convention: 'TITLE: ...' first line.
    if not body:
        return ""
    first = body.splitlines()[0].strip()
    return first[6:].strip() if first.upper().startswith("TITLE:") else first[:80]


def reconcile_dossier(session_id="qt_session"):
    """Return a read-only dossier: FACT verdicts (identical source-set redistills)
    + JUDGMENT verdicts (overlap/title-echo). Mutates nothing. The agent decides."""
    conn = connect()
    rows = conn.execute(
        "SELECT d.event_id, d.path, d.body, e.seq "
        "FROM documents d JOIN events e ON e.id = d.event_id "
        "WHERE d.kind = 'distillate' AND e.session_id = ? "
        "ORDER BY e.seq",
        (session_id,),
    ).fetchall()

    items = []
    for eid, path, body, seq in rows:
        items.append({
            "event_id": eid, "seq": seq,
            "sources": _sources_of(path), "title": _title_of(body),
        })

    # FACT: group by exact source-set; within a group the highest seq is canonical,
    # every earlier one is a superseded redistill (the 969 phantom class).
    by_set = {}
    for it in items:
        if it["sources"]:
            by_set.setdefault(it["sources"], []).append(it)

    facts = []
    superseded_eids = set()
    for src, grp in by_set.items():
        if len(grp) < 2:
            continue
        grp.sort(key=lambda x: x["seq"])
        canonical = grp[-1]
        for older in grp[:-1]:
            superseded_eids.add(older["event_id"])
            facts.append({
                "verdict": "supersede",
                "target": older["event_id"], "target_seq": older["seq"],
                "canonical": canonical["event_id"], "canonical_seq": canonical["seq"],
                "reason": "identical source-set redistill",
                "title": older["title"],
            })

    # JUDGMENT: overlapping-but-not-equal source-sets, OR echoed titles across
    # non-identical sets. Not resolved here - briefed for the agent (consult).
    judgments = []
    live = [it for it in items if it["event_id"] not in superseded_eids]
    for i, a in enumerate(live):
        for b in live[i + 1:]:
            if a["sources"] and b["sources"] and a["sources"] != b["sources"]:
                inter = a["sources"] & b["sources"]
                same_title = a["title"] and a["title"] == b["title"]
                if inter or same_title:
                    judgments.append({
                        "verdict": "consult",
                        "pair": [a["event_id"], b["event_id"]],
                        "overlap_eids": sorted(inter),
                        "title_echo": bool(same_title),
                        "reason": "overlapping sources" if inter else "title echo",
                    })

    return {
        "session_id": session_id,
        "total_distillates": len(items),
        "facts": facts,               # unambiguous - self-resolvable (supersede)
        "judgments": judgments,       # ambiguous - agent decides (consult)
        "reference_check": "stub: no finding_refs/tasks table on disk (memory.md s4.3)",
    }


# --- K1 rung 2: reversible supersede overlay (append-only, newest-wins by seq) ---
# Distillates ARE in search_index as of K2(995, store_compaction.reindex_distillates
# + distill_span FTS insert). "Reap a redistill" = append a
# `distillate_dropped` overlay the read-side dedup (969) + future K2 search honor;
# reversible by a later `distillate_restored`. NEVER a DELETE, never a row mutation.

_DROP = "distillate_dropped"
_RESTORE = "distillate_restored"


def standing_dropped(session_id="qt_session"):
    """The set of distillate eids currently dropped: for each target, the newest
    drop/restore overlay by seq wins (append-only reconcile)."""
    from agentkern.store_db import connect
    c = connect()
    rows = c.execute(
        "SELECT d.path, e.seq FROM documents d JOIN events e ON e.id = d.event_id "
        "WHERE d.kind IN (?, ?) AND e.session_id = ? ORDER BY e.seq",
        (_DROP, _RESTORE, session_id),
    ).fetchall()
    # path shape: '<kind>?target=<eid>'; last write per target decides
    state = {}
    for path, seq in rows:
        if not path or "target=" not in path:
            continue
        tgt = path.split("target=", 1)[1].split("&", 1)[0]
        kind_dropped = path.startswith(_DROP)
        state[tgt] = kind_dropped
    return {t for t, dropped in state.items() if dropped}


def _overlay(kind, target_eids, session_id):
    from agentkern.store_db import connect, append_event
    if not target_eids:
        return []
    c = connect()
    written = []
    try:
        for tgt in target_eids:
            eid, _seq = append_event(c, stream="session", type_=kind,
                                     session_id=session_id)
            c.execute(
                "INSERT INTO documents(event_id, kind, path, body) VALUES (?,?,?,?)",
                (eid, kind, kind + "?target=" + tgt, ""),
            )
            written.append(tgt)
        c.commit()
    except Exception:
        c.rollback()
        raise
    return written


def apply_supersede(target_eids, session_id="qt_session"):
    """CONFIRM tier: drop the given distillate eids from active recall/dedup.
    Reversible via restore_supersede. Appends only; mutates no distillate row."""
    return _overlay(_DROP, list(target_eids), session_id)


def restore_supersede(target_eids, session_id="qt_session"):
    """Undo apply_supersede for the given eids (append a restore overlay)."""
    return _overlay(_RESTORE, list(target_eids), session_id)


def suggest_supersede(session_id="qt_session"):
    """SUGGEST tier: the FACT-verdict eids from the dossier that are not already
    dropped - the proposal a human/agent confirms before apply_supersede."""
    dossier = reconcile_dossier(session_id)
    already = standing_dropped(session_id)
    return [f["target"] for f in dossier["facts"] if f["target"] not in already]
