"""Read-only reconcile dossier (K1 rung 1): the deterministic BRIEF, never the decider.

memory.md s4.3 - the supersession check over distillates. On disk the source range
is the `sources=` eid-set in documents.path (NOT a seq column; findings.source_*_seq
are NULL). Identical eid-set = redistill (FACT: later seq supersedes). Overlapping-
but-not-equal = JUDGMENT (consult the agent). Touches NOTHING - returns a dossier.
"""
from urllib.parse import urlparse, parse_qs

from agentkern.store_db import connect


def _sources_of(path):
    # documents.path shape: 'kb/distillate?sources=<eid>[,<eid>...]'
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
