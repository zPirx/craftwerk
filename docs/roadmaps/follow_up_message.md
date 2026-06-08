Continue Dev-Center. Open ROADMAP_V9.md + read_first_dev.md, run §11 (now includes
the 337 INVOKE-CHECK — both keystones must print OK, not just import-resolve).

DONE last session (335/336/337, committed 129ded3 + checkout): Token Inspector
render bug FIXED. Root was the 329/326 extraction class — store_cleanup never
imported _message_from_row/_summary_message_from_row, store_files never imported
_current_seq_value; NameErrors swallowed by bare excepts -> tokens=0 / empty Files
panel. Lazy-imported at call site. §11 now invokes+asserts (337). 334 was a wrong
guess, reverted.

FRONTIER = preset-deselect checked-set bug. Deselecting a preset clears the explorer
GLYPH but NOT FileTreeModel.self.checked (D1b source of truth, 313-319) -> export.txt
/ copy / duplicate read the stale set. INVERSE of the 315-319 paint asymmetry. RISKY,
OWN RUNWAY — do NOT tail-splice. Probe-first (§4a): trace set_selected_by_paths vs the
preset-deselect path, find the skipped checked-set write, confirm on disk BEFORE
patching. Run test_agent_review before+after + a live smoke (deselect preset, check
the export row + explorer glyph agree).

OWED (not blocking): live delta-0 unverified — 57k computed (35234 turns + 16235
summaries + ~6.2k baseline) vs counter 48.9k; eyeball Workshop, likely in_ctx=2 stub
accounting (28 evicted in_assembler). session_start.sh `>>` footer text stale.

After the bug: B1 snapshots (the recovery net to test cleanup/delete). New panel —
resolve session-id reuse + working-tree policy FIRST (agreed to discuss before build).

Preset: ROADMAP_V9.md, read_first_dev.md, ui_qt/file_tree.py, ui_qt/panel_base.py.




Continue Dev-Center. Open ROADMAP_V9.md + read_first_dev.md, run §11 reconcile. FRONTIER = the Token Inspector render bug (BLOCKER), not A5 — A5 is built (329-333).
The bug: inspector shows only Instructions (~6.2k); chat counter = 48.9k. It is NOT data: context_manifest('qt_session') returns 1765 turns, 203 in_assembler — healthy. The inspector PANEL stopped consuming the manifest's turn rows. Probe token_inspector.render_data/_prefetched (patch301) and context_inspector_data — confirm it reads context_manifest('qt_session') and that the 203 in_assembler turns reach _row. Likely a post-329/330 wiring break or a stale prefetch. Probe-first (§4a) — descend to the manifest output, don't trust the panel. §7 invariant: inspector total must reconcile to the counter (delta 0).
Do NOT run the context-cleanup or delete skill until the inspector reconciles — I need to see the real context before trusting any drop/delete.
After the fix: B1 snapshots (save/restore session) so I can safely test the cleanup+delete skill. New panel; resolve session-id reuse + working-tree policy first (we agreed to discuss before building).
Preset: ROADMAP_V9.md, read_first_dev.md, ui_qt/components/token_inspector.py, ui_qt/agent_controller.py.
