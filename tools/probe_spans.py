#!/usr/bin/env python3
"""probe502: ground-truth skill_spans vs raw events - is 'active' wrong in DATA or only in the stale PANEL?"""
from dev_center.core import store_skills, store_db
rows = store_skills.skill_spans("qt_session") or []
print(f"--- skill_spans(): {len(rows)} rows (last 8) ---")
for sp in rows[-8:]:
    print(f"  {sp.get('name'):<22} active={sp.get('active')} "
          f"seq {sp.get('from_seq')}->{sp.get('to_seq')} "
          f"tools={len(sp.get('tools') or [])}:{(sp.get('tools') or [])[:4]} "
          f"files={len(sp.get('files') or [])}")
print("--- raw skill_start/skill_end events (last 10) ---")
c = store_db.connect()
for r in c.execute("SELECT seq, type FROM events WHERE session_id='qt_session' "
                   "AND type IN ('skill_start','skill_end') ORDER BY seq DESC LIMIT 10"):
    print(f"  seq {r[0]}  {r[1]}")
print("✅ PROBE OK")
